"""Read-only data-center API (PHASE 1). Trading / settings endpoints arrive in PHASE 3/5."""
import os
from datetime import date, datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aqt.capability import capability, refusal
from aqt.config import get_settings
from aqt.db import get_engine, session_scope
from aqt.models import (
    DailyPrice, DataQualityIssue, DataSourceStatus, InstitutionalTrade, JobRun, MarketIndex,
    MonthlyRevenue, Notification, Security, SystemState, TechnicalIndicator,
)
from aqt.schema_guard import schema_status

app = FastAPI(title="AI Quant Trader — Taiwan (SIMULATION ONLY)", version="0.1.0")


def db():
    with session_scope(get_engine()) as s:
        yield s


def _sec(s: Session, code: str, market: str | None) -> Security:
    q = select(Security).where(Security.code == code)
    if market:
        q = q.where(Security.market == market.upper())
    secs = s.scalars(q).all()
    if not secs:
        raise HTTPException(404, f"unknown security {code}")
    if len(secs) > 1:
        raise HTTPException(409, f"{code} exists in several markets; pass ?market=")
    return secs[0]


@app.get("/api/health")
def health(s: Session = Depends(db)):
    s.execute(text("select 1"))
    safe = s.get(SystemState, "safe_mode")
    readiness = s.get(SystemState, "data_readiness")
    last = s.execute(select(JobRun.job_name, JobRun.status, JobRun.finished_at)
                     .where(JobRun.job_name == "daily_update").order_by(JobRun.started_at.desc()).limit(1)).first()
    latest = s.scalar(select(func.max(DailyPrice.trade_date)))
    sources = s.scalars(select(DataSourceStatus)).all()
    stale_hours = None
    if latest:
        stale_hours = (datetime.now(timezone.utc) - datetime.combine(latest, datetime.min.time(), timezone.utc)
                       ).total_seconds() / 3600
    return {
        "status": "ok", "trading_mode": get_settings().trading_mode,
        "build_commit": os.environ.get("AQT_BUILD_COMMIT", "unknown"),
        "schema": schema_status(s.get_bind()),
        "safe_mode": safe.value if safe else {"on": False},
        # never a single "backtest_ready": technical and fundamental readiness are separate (integrity-check)
        "data_readiness": readiness.value if readiness else {
            "technical_backtest_ready": False, "fundamental_backtest_ready": False,
            "fundamental_not_ready_reason": "integrity-check has not been run"},
        "latest_price_date": latest, "hours_since_latest_price_date": stale_hours,
        "last_daily_update": dict(last._mapping) if last else None,
        "sources_down": [f"{x.source}/{x.dataset}" for x in sources if x.status == "DOWN"],
        "realtime_quotes": {"available": False,
                            "note": "未接入合法授權即時行情；盤後資料為交易所公開資料，盤中僅有延遲快照"},
    }


@app.get("/api/data/sources")
def sources(s: Session = Depends(db)):
    return [dict(source=x.source, dataset=x.dataset, status=x.status, last_success_at=x.last_success_at,
                 last_failure_at=x.last_failure_at, last_error=x.last_error,
                 consecutive_failures=x.consecutive_failures, latest_data_date=x.latest_data_date)
            for x in s.scalars(select(DataSourceStatus).order_by(DataSourceStatus.source, DataSourceStatus.dataset))]


@app.get("/api/data/coverage")
def coverage(s: Session = Depends(db)):
    def span(model, col):
        lo, hi, n = s.execute(select(func.min(col), func.max(col), func.count()).select_from(model)).one()
        return {"from": lo, "to": hi, "rows": n}
    with capability("OPERATIONS_METADATA"):  # date range and row count only
        institutional = span(InstitutionalTrade, InstitutionalTrade.trade_date)
    return {
        "securities": s.scalar(select(func.count()).select_from(Security)),
        "securities_delisted": s.scalar(select(func.count()).select_from(Security).where(Security.status == "DELISTED")),
        "daily_prices": span(DailyPrice, DailyPrice.trade_date),
        "technical_indicators": span(TechnicalIndicator, TechnicalIndicator.trade_date),
        "institutional_trades": institutional,
        "monthly_revenues": span(MonthlyRevenue, MonthlyRevenue.period),
        "market_indices": span(MarketIndex, MarketIndex.trade_date),
    }


@app.get("/api/data/quality")
def quality_issues(trade_date: date | None = None, severity: str | None = None, limit: int = 200,
                   s: Session = Depends(db)):
    q = select(DataQualityIssue).order_by(DataQualityIssue.id.desc()).limit(min(limit, 1000))
    if trade_date:
        q = q.where(DataQualityIssue.trade_date == trade_date)
    if severity:
        q = q.where(DataQualityIssue.severity == severity.upper())
    return [dict(id=i.id, check=i.check_name, severity=i.severity, dataset=i.dataset, security_id=i.security_id,
                 trade_date=i.trade_date, detail=i.detail, created_at=i.created_at) for i in s.scalars(q)]


@app.get("/api/jobs")
def jobs(limit: int = 50, s: Session = Depends(db)):
    q = select(JobRun).order_by(JobRun.started_at.desc()).limit(min(limit, 500))
    return [dict(id=j.id, job=j.job_name, status=j.status, started_at=j.started_at, finished_at=j.finished_at,
                 params=j.params, result=j.result, error=(j.error or "")[-500:] or None) for j in s.scalars(q)]


@app.get("/api/notifications")
def notifications(limit: int = 50, s: Session = Depends(db)):
    q = select(Notification).order_by(Notification.id.desc()).limit(min(limit, 500))
    return [dict(id=n.id, level=n.level, title=n.title, body=n.body, created_at=n.created_at) for n in s.scalars(q)]


@app.get("/api/stocks")
def stocks(q: str | None = None, market: str | None = None, status: str | None = None,
           limit: int = Query(100, le=5000), s: Session = Depends(db)):
    stmt = select(Security).order_by(Security.market, Security.code).limit(limit)
    if q:
        stmt = stmt.where((Security.code.like(f"{q}%")) | (Security.name.like(f"%{q}%")))
    if market:
        stmt = stmt.where(Security.market == market.upper())
    if status:
        stmt = stmt.where(Security.status == status.upper())
    return [dict(id=x.id, code=x.code, name=x.name, market=x.market, type=x.security_type, industry=x.industry,
                 status=x.status, listed_date=x.listed_date, delisted_date=x.delisted_date,
                 first_seen_date=x.first_seen_date, last_seen_date=x.last_seen_date) for x in s.scalars(stmt)]


@app.get("/api/stocks/{code}/prices")
def prices(code: str, market: str | None = None, start: date | None = None, end: date | None = None,
           adjusted: bool = False, s: Session = Depends(db)):
    sec = _sec(s, code, market)
    end = end or date.today()
    start = start or end - timedelta(days=365)
    rows = s.scalars(select(DailyPrice).where(DailyPrice.security_id == sec.id,
                                              DailyPrice.trade_date.between(start, end))
                     .order_by(DailyPrice.trade_date)).all()

    def px(v, f):
        return None if v is None else float(v) * (float(f) if adjusted else 1.0)
    return {"code": sec.code, "name": sec.name, "market": sec.market, "adjusted": adjusted,
            "data": [dict(date=r.trade_date, open=px(r.open, r.adj_factor), high=px(r.high, r.adj_factor),
                          low=px(r.low, r.adj_factor), close=px(r.close, r.adj_factor), volume=r.volume,
                          turnover=r.turnover, prev_close=r.prev_close, limit_up=r.limit_up, limit_down=r.limit_down,
                          source=r.source, available_at=r.available_at) for r in rows]}


@app.get("/api/stocks/{code}/indicators")
def indicators(code: str, market: str | None = None, start: date | None = None, end: date | None = None,
               s: Session = Depends(db)):
    sec = _sec(s, code, market)
    end = end or date.today()
    start = start or end - timedelta(days=180)
    rows = s.scalars(select(TechnicalIndicator).where(TechnicalIndicator.security_id == sec.id,
                                                      TechnicalIndicator.trade_date.between(start, end))
                     .order_by(TechnicalIndicator.trade_date)).all()
    cols = [c.name for c in TechnicalIndicator.__table__.columns if c.name not in ("security_id",)]
    return {"code": sec.code, "market": sec.market, "data": [{c: getattr(r, c) for c in cols} for r in rows]}


@app.get("/api/stocks/{code}/institutional")
def institutional(code: str, response: Response, market: str | None = None, days: int = 60, purpose: str | None = None,
                  s: Session = Depends(db)):
    if purpose != "display":  # refused by default: not a research input
        raise HTTPException(403, refusal("institutional_trades"))
    sec = _sec(s, code, market)
    with capability("DISPLAY"):
        rows = s.scalars(select(InstitutionalTrade).where(InstitutionalTrade.security_id == sec.id)
                         .order_by(InstitutionalTrade.trade_date.desc()).limit(days)).all()
    response.headers["X-PIT-Not-For-Research"] = "true"
    return {"code": sec.code, "pit_warning": "display only, not for research: " + refusal("institutional_trades"),
            "data": [dict(date=r.trade_date, foreign_net=r.foreign_net, trust_net=r.trust_net,
                                            dealer_net=r.dealer_net, total_net=r.total_net) for r in rows]}


# ------------------------------------------------------------------ PHASE 3: simulated accounts (read-only)
SIM_NOTE = ("SIMULATION ONLY. Decisions after the close, fills at the next open from official end-of-day data "
            "(not real-time quotes). All figures net of commission, tax and slippage.")


def _account_or_404(s: Session, account_id: int):
    from aqt.models import SimAccount
    a = s.get(SimAccount, account_id)
    if a is None:
        raise HTTPException(404, f"unknown simulated account {account_id}")
    return a


@app.get("/api/sim/accounts")
def sim_accounts(s: Session = Depends(db)):
    from aqt.sim.report import status
    return {"note": SIM_NOTE, "data": status(s)}


@app.get("/api/sim/accounts/{account_id}/equity")
def sim_equity(account_id: int, s: Session = Depends(db)):
    from aqt.models import EquitySnapshot
    _account_or_404(s, account_id)
    rows = s.scalars(select(EquitySnapshot).where(EquitySnapshot.account_id == account_id)
                     .order_by(EquitySnapshot.snap_date)).all()
    return {"note": SIM_NOTE, "data": [dict(date=r.snap_date, cash=r.cash, market_value=r.market_value,
                                            total_equity=r.total_equity, realized_pnl=r.realized_pnl,
                                            unrealized_pnl=r.unrealized_pnl, drawdown_pct=r.drawdown_pct)
                                       for r in rows]}


@app.get("/api/sim/accounts/{account_id}/decisions")
def sim_decisions(account_id: int, limit: int = Query(100, le=1000), s: Session = Depends(db)):
    """Every decision with its reasoning and risk check, including refused and SKIP ones."""
    from aqt.models import TradeDecision
    _account_or_404(s, account_id)
    rows = s.scalars(select(TradeDecision).where(TradeDecision.account_id == account_id)
                     .order_by(TradeDecision.id.desc()).limit(limit)).all()
    return {"note": SIM_NOTE, "data": [dict(id=r.id, decided_at=r.decided_at, action=r.action,
                                            security_id=r.security_id, approved=r.approved, reasoning=r.reasoning,
                                            risk_rule=(r.risk_check or {}).get("verdict", {}).get("rule"),
                                            planned_stop=r.planned_stop, planned_target=r.planned_target,
                                            row_hash=r.row_hash) for r in rows]}


@app.get("/api/sim/accounts/{account_id}/trades")
def sim_trades(account_id: int, s: Session = Depends(db)):
    """Fills (every execution) and closed round trips (win rate counts only these)."""
    from aqt.models import ClosedTrade, Fill
    _account_or_404(s, account_id)
    fills = s.scalars(select(Fill).where(Fill.account_id == account_id).order_by(Fill.id)).all()
    closed = s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == account_id).order_by(ClosedTrade.id)).all()
    return {"note": SIM_NOTE,
            "fills": [dict(id=f.id, time=f.fill_time, security_id=f.security_id, side=f.side, quantity=f.quantity,
                           reference_price=f.reference_price, fill_price=f.fill_price, commission=f.commission,
                           tax=f.tax, slippage_cost=f.slippage_cost, net_amount=f.net_amount,
                           price_source=f.price_source, price_delay_seconds=f.price_delay_seconds) for f in fills],
            "closed_trades": [dict(id=t.id, security_id=t.security_id, entry_time=t.entry_time, exit_time=t.exit_time,
                                   quantity=t.quantity, net_pnl=t.net_pnl, return_pct=t.return_pct,
                                   exit_reason=t.exit_reason, holding_days=t.holding_days) for t in closed]}


@app.get("/api/sim/accounts/{account_id}/summaries")
def sim_summaries(account_id: int, limit: int = Query(30, le=365), s: Session = Depends(db)):
    """Daily decision summaries (Claude-written or code fallback; `source` says which). Reports only."""
    from aqt.models import Review
    _account_or_404(s, account_id)
    rows = s.scalars(select(Review).where(Review.period_type == "DAILY",
                                          Review.title.like(f"sim account {account_id} decisions %"))
                     .order_by(Review.period_start.desc()).limit(limit)).all()
    return {"note": SIM_NOTE + " Summaries describe decisions already made by code; they are not advice.",
            "data": [dict(date=r.period_start, source=(r.findings or {}).get("source"), content_md=r.content_md,
                          llm_call_id=r.llm_call_id, decision_ids=(r.findings or {}).get("decision_ids"))
                     for r in rows]}


# ------------------------------------------------------------------ PHASE 4: market scan (read-only)
@app.get("/api/scan/latest")
def scan_latest(limit: int = Query(50, le=2000), s: Session = Depends(db)):
    from aqt.models import MarketRegime, ScanRun, StockScore
    run = s.scalar(select(ScanRun).order_by(ScanRun.scan_date.desc(), ScanRun.id.desc()).limit(1))
    if run is None:
        return {"data": [], "note": "no scan yet"}
    reg = s.get(MarketRegime, run.scan_date)
    rows = s.execute(select(StockScore, Security.code, Security.name, Security.market)
                     .join(Security, Security.id == StockScore.security_id)
                     .where(StockScore.scan_run_id == run.id).order_by(StockScore.rank).limit(limit)).all()
    return {"scan_date": run.scan_date, "data_cutoff_at": run.data_cutoff_at, "scoring_version": run.scoring_version,
            "regime": reg.regime if reg else None, "universe_count": run.universe_count,
            "exclusions": run.exclusions,
            "note": "Score = ranking tool from technical data only; not a probability of profit.",
            "data": [dict(rank=x.rank, code=code, name=name, market=mkt, total=x.total, trend=x.trend,
                          momentum=x.momentum, volume=x.volume, risk=x.risk) for x, code, name, mkt in rows]}


# ------------------------------------------------------------------ PHASE 5: website endpoints
from aqt.api.web import router as _web_router  # noqa: E402

app.include_router(_web_router)
