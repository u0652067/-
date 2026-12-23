"""Daily scan: regime + scores for every stock of the point-in-time universe, written to scan_runs /
stock_scores. Uses only data known at the decision time (DataView). Excluded stocks are counted by reason."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from aqt.data.pit import DECISION_TIME, at_tpe
from aqt.models import MarketRegime, ScanRun, StockScore
from aqt.research.dataview import DataView
from aqt.research.regimes import REGIME_INDEX, regime_labels
from aqt.scan.score import MIN_HISTORY, SCORING_VERSION, WEIGHTS, raw_factors, scores


def market_regime(view: DataView) -> dict:
    closes = view.index_close(REGIME_INDEX, lookback_days=400)
    if closes.empty:
        return {"regime": "UNKNOWN", "detail": {"reason": f"no {REGIME_INDEX} data"}}
    label = regime_labels(closes).get(closes.index[-1], "UNKNOWN")
    ma = closes.tail(200).mean() if len(closes) >= 200 else None
    vol = float(closes.pct_change().tail(20).std()) if len(closes) > 20 else None
    return {"regime": label, "as_of": str(closes.index[-1]),
            "trend_score": None if ma is None else float(closes.iloc[-1] / ma - 1), "volatility": vol,
            "detail": {"index": REGIME_INDEX, "rule": "close vs MA200; 20d vol vs its past median"}}


def scan(session: Session, d: date) -> dict:
    """Idempotent per (date, scoring version): an existing scan for the day is returned, not rewritten."""
    existing = session.scalar(select(ScanRun).where(ScanRun.scan_date == d, ScanRun.scoring_version == SCORING_VERSION))
    if existing is not None:
        return {"scan_run_id": existing.id, "existing": True}
    view = DataView(session, d)
    u = view.universe()
    eligible = list(u.eligible)
    hist = view.history(eligible, lookback_days=MIN_HISTORY + 5)
    raw = raw_factors(hist, d)
    sc = scores(raw)
    exclusions = u.exclusion_counts()
    short = len(eligible) - len(raw)
    if short:
        exclusions = {**exclusions, "scan_history_short": short}
    reg = market_regime(view)
    row = session.get(MarketRegime, d)
    if row is None:
        session.add(MarketRegime(regime_date=d, regime=reg["regime"], trend_score=reg.get("trend_score"),
                                 volatility=reg.get("volatility"), breadth=None, detail=reg.get("detail", {})))
    run = ScanRun(scan_date=d, data_cutoff_at=at_tpe(d, DECISION_TIME), universe_count=len(raw),
                  excluded_count=sum(exclusions.values()), exclusions=exclusions, scoring_version=SCORING_VERSION)
    session.add(run)
    session.flush()
    rawi = raw.set_index("sid")
    for r in sc.itertuples():
        f = rawi.loc[r.sid]
        session.add(StockScore(scan_run_id=run.id, security_id=int(r.sid), rank=int(r.rank), total=float(r.total),
                               trend=_n(r.trend), momentum=_n(r.momentum), volume=_n(r.volume), risk=_n(r.risk),
                               chip=None, fundamental=None, regime_fit=None,
                               detail={"raw": {k: _n(f[k]) for k in ("trend", "momentum", "volume", "volatility")},
                                       "weights": WEIGHTS, "regime": reg["regime"],
                                       "note": "ranking tool, not a probability of profit"}))
    session.flush()
    return {"scan_run_id": run.id, "existing": False, "scored": len(sc), "regime": reg["regime"],
            "excluded": exclusions}


def _n(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if x != x else x
