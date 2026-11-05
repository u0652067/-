"""Point-in-time guard for datasets whose `available_at` is a fixed rule, not an observation.

Institutional trades are revised after the fixed 16:30 (2026-11-02: 41 securities changed between the 17:45 and
22:15 fetches). The tables keep only the last version with the same rule time, so reading them can show a value
that did not exist yet. Nothing in research may read these tables.

`institutional_as_observed` is the only permitted path: it rebuilds what this system had actually received at the
decision time from append-only raw_payloads, using `fetched_at`. No observation means no data: history fetched years
later is therefore empty for past decisions, which is the intended fail-closed result.
"""
import functools
import gzip
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

RESTRICTED_TABLES = {
    "institutional_trades": "revised after the fixed 16:30 rule time; only the last version is stored",
    "margin_trades": "fixed 21:30 rule time; real publication time is not observed",
    "valuations": "fixed 17:30 rule time; real publication time is not observed",
}
_TAGS = {"TWSE": "twse_institutional", "TPEX": "tpex_institutional"}
COLUMNS = ["sid", "d", "foreign_net", "trust_net", "dealer_net", "total_net", "observed_at", "raw_payload_id"]


class DatasetNotAllowed(RuntimeError):
    pass


_GUARD: ContextVar[bool] = ContextVar("aqt_research_guard", default=False)
_RESTRICTED_SQL = re.compile(r"\b(" + "|".join(RESTRICTED_TABLES) + r")\b")


def refusal(table: str) -> str:
    return (f"{table} is not allowed in research: PIT revision-time risk ({RESTRICTED_TABLES[table]}). "
            "It cannot prove what was known at the decision time.")


@event.listens_for(Engine, "before_cursor_execute")
def _refuse_restricted(conn, cursor, statement, parameters, context, executemany):
    """Applies to every query, however it was written, while a research entry point is running."""
    if _GUARD.get():
        hit = _RESTRICTED_SQL.search(statement)
        if hit:
            raise DatasetNotAllowed(refusal(hit.group(1)))


@contextmanager
def research_guard():
    token = _GUARD.set(True)
    try:
        yield
    finally:
        _GUARD.reset(token)


def guarded(fn):
    """Marks a backtest, research or selection entry point: the restricted tables are refused inside it."""
    @functools.wraps(fn)
    def run(*a, **k):
        with research_guard():
            return fn(*a, **k)
    run.research_guarded = True
    return run


def institutional_as_observed(session: Session, security_ids: list[int], as_of: date, decision_at: datetime,
                              lookback_days: int = 20) -> pd.DataFrame:
    """Newest version of each trading day's response that had been fetched by `decision_at`."""
    if decision_at.tzinfo is None:
        raise ValueError("decision_at must be timezone-aware")
    from aqt.data.pipeline import DAILY  # the pipeline imports the data layer; keep research imports light
    if not security_ids:
        return pd.DataFrame(columns=COLUMNS)
    since = as_of - timedelta(days=lookback_days * 2 + 10)
    rows = []
    for market, tag in _TAGS.items():
        codes = {c: sid for sid, c in session.execute(text(
            "SELECT id, code FROM securities WHERE market=:m AND id = ANY(:i)"), {"m": market, "i": security_ids})}
        if not codes:
            continue
        raws = session.execute(text(
            "SELECT DISTINCT ON (data_date) id, data_date, fetched_at, content_gz FROM raw_payloads "
            "WHERE dataset=:t AND data_date > :a AND data_date <= :b AND fetched_at <= :f "
            "AND http_status = 200 AND parse_status = 'OK' ORDER BY data_date, fetched_at DESC, id DESC"),
            {"t": tag, "a": since, "b": as_of, "f": decision_at}).mappings().all()
        parse = DAILY[(market, "institutional")][2]
        for raw in raws:
            for r in parse(json.loads(gzip.decompress(raw["content_gz"])), raw["data_date"]).records:
                if r.code in codes:
                    rows.append((codes[r.code], raw["data_date"], r.foreign_net, r.trust_net, r.dealer_net, r.total_net,
                                 raw["fetched_at"], raw["id"]))
    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        return df
    days = sorted(df.d.unique())[-lookback_days:]
    return df[df.d.isin(days)].sort_values(["sid", "d"]).reset_index(drop=True)
