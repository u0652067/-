"""Technical scores (pure computation on point-in-time history). Each component is a cross-sectional
percentile in [0, 100] among the scanned stocks; higher is better (risk is inverted: calmer scores higher)."""
import math

import pandas as pd

SCORING_VERSION = "tech_v1"
WEIGHTS = {"trend": 0.30, "momentum": 0.30, "volume": 0.15, "risk": 0.25}
MIN_HISTORY = 60


def raw_factors(hist: pd.DataFrame, as_of) -> pd.DataFrame:
    """hist: DataView.history() rows (sid, d, adj_close, volume). One row per sid with a bar on `as_of`
    and at least MIN_HISTORY bars: trend, momentum (20-day return), volume ratio (5d / 20d), volatility."""
    rows = []
    for sid, g in hist.groupby("sid", sort=True):
        g = g.sort_values("d")
        if g.d.iloc[-1] != as_of or len(g) < MIN_HISTORY:
            continue
        c = g.adj_close.astype(float).reset_index(drop=True)
        v = g.volume.astype(float).reset_index(drop=True)
        ma20, ma60 = c.tail(20).mean(), c.tail(60).mean()
        ret = c.pct_change().dropna()
        vol20 = v.tail(20).mean()
        rows.append({
            "sid": int(sid), "close": float(c.iloc[-1]),
            "trend": (c.iloc[-1] / ma20 - 1) + (ma20 / ma60 - 1),
            "momentum": c.iloc[-1] / c.iloc[-21] - 1,
            "volume": (v.tail(5).mean() / vol20) if vol20 > 0 else float("nan"),
            "volatility": float(ret.tail(20).std()),
        })
    return pd.DataFrame(rows, columns=["sid", "close", "trend", "momentum", "volume", "volatility"])


def _pct(s: pd.Series, higher_is_better: bool = True) -> pd.Series:
    r = s.rank(pct=True, method="average", ascending=higher_is_better)
    return (r * 100).where(s.notna())


def scores(raw: pd.DataFrame) -> pd.DataFrame:
    """Component percentiles, weighted total (missing components are left out and the weights renormalised),
    rank 1 = best; ties broken by security id so the order is deterministic."""
    if raw.empty:
        return pd.DataFrame(columns=["sid", "trend", "momentum", "volume", "risk", "total", "rank"])
    out = pd.DataFrame({"sid": raw.sid,
                        "trend": _pct(raw.trend), "momentum": _pct(raw.momentum),
                        "volume": _pct(raw.volume), "risk": _pct(raw.volatility, higher_is_better=False)})
    def total(r):
        parts = [(WEIGHTS[k], r[k]) for k in WEIGHTS if not (r[k] is None or (isinstance(r[k], float) and math.isnan(r[k])))]
        w = sum(p[0] for p in parts)
        return sum(a * b for a, b in parts) / w if w else float("nan")
    out["total"] = out.apply(total, axis=1)
    out = out.sort_values(["total", "sid"], ascending=[False, True]).reset_index(drop=True)
    out["rank"] = range(1, len(out) + 1)
    return out
