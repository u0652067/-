"""Immutable fingerprint of the exact data a backtest can read.

For every table the engine, the DataView or the universe reads, the rows of the period
[start - LOOKBACK, end] are serialised in a fixed order and hashed per calendar month in PostgreSQL
(sha256). The result is a manifest {table: {YYYY-MM: sha256}} plus one overall sha256 over the
manifest. Changing any value of any row in the period — one price, one limit, one restriction date,
one quality classification — changes the fingerprint; counts or max ids alone would not.

The queries are SQLAlchemy constructs on mapped tables, not raw SQL: a research entry point refuses statements that
cannot be classified by their table objects (aqt.capability). The text they produce is the same as the earlier raw
version (tests compare the two) for every table except data_quality_issues, which is read through the provenance
view: issues about restricted datasets, and issues known only after the last decision time of the window, are not part of what a
backtest can see, so they are not part of its data version.
"""
import hashlib
import json
from datetime import date, timedelta

from sqlalchemy import and_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from aqt.capability import quality_view, require_cutoff
from aqt.data.pit import DECISION_TIME, at_tpe
from aqt.models import CorporateAction, DailyPrice, DataQualityIssue, MarketIndex, Security, TradingRestriction

LOOKBACK_DAYS = 400  # universe history (130 d) + indicator windows + walk-forward warm-up, generously

# table -> (model, date column for the period filter / month bucket, ordered columns, serialised columns)
_TABLES = {
    "daily_prices": (DailyPrice, "trade_date", ("security_id", "trade_date"),
                     ("security_id", "trade_date", "open", "high", "low", "close", "change", "volume", "turnover",
                      "transactions", "prev_close", "limit_up", "limit_down", "adj_factor", "is_suspended",
                      "available_at")),
    "corporate_actions": (CorporateAction, "ex_date", ("security_id", "ex_date", "action_type"),
                          ("id", "security_id", "ex_date", "action_type", "prev_close", "ref_price", "cash_dividend",
                           "stock_dividend_ratio", "available_at")),
    "trading_restrictions": (TradingRestriction, "start_date", ("security_id", "restriction_type", "start_date", "source"),
                             ("security_id", "restriction_type", "start_date", "end_date", "announced_date", "source",
                              "available_at")),
    "data_quality_issues": (DataQualityIssue, "trade_date", ("id",),
                            ("id", "check_name", "severity", "security_id", "trade_date", "classification",
                             "blocks_backtest", "known_at", "effective_at", "detection_method")),
    "market_indices": (MarketIndex, "trade_date", ("index_code", "trade_date"),
                       ("index_code", "trade_date", "close", "available_at")),
}


def _row(t, cols):
    return func.concat_ws(literal("|"), *[t.c[c] for c in cols])


def _agg(t, cols, order):
    return func.string_agg(_row(t, cols), aggregate_order_by(literal("\n"), *[t.c[c] for c in order]))


def _sha(expr):
    return func.encode(func.sha256(func.convert_to(expr, literal("UTF8"))), literal("hex"))


def fingerprint_window(start: date, end: date) -> tuple[date, date]:
    """The data dates a fingerprint of [start, end] covers: [start - LOOKBACK_DAYS, end]. As (since, as_of) in the convention of
    ResearchSession (data_date > since AND data_date <= as_of), so since is one day before the first covered date."""
    return start - timedelta(days=LOOKBACK_DAYS) - timedelta(days=1), end


def data_fingerprint(session: Session, start: date, end: date, decision_at=None) -> dict:
    """`decision_at` is the last decision time the data version covers; by default the decision time of `end`. Quality issues
    known or in effect only after it are not part of this version: a later discovery cannot change an earlier run's data version
    (stored runs it affects are flagged by run_validity instead)."""
    decision_at = require_cutoff(decision_at if decision_at is not None else at_tpe(end, DECISION_TIME), "data_fingerprint")
    lo = start - timedelta(days=LOOKBACK_DAYS)
    manifest: dict[str, dict[str, str]] = {}
    for name, (model, dcol, order, cols) in _TABLES.items():
        # quality issues enter the data version only through the provenance view (no restricted-derived flags)
        t = quality_view(decision_at) if name == "data_quality_issues" else model.__table__
        month = func.to_char(t.c[dcol], literal("YYYY-MM"))
        q = (select(month.label("m"), func.count().label("n"), _sha(_agg(t, cols, order)).label("h"))
             .where(t.c[dcol].between(lo, end)).group_by(month).order_by(month))
        manifest[name] = {m: f"{n}:{h}" for m, n, h in session.execute(q).all()}
    # restrictions that started before the window but are still open or overlap it
    r = TradingRestriction.__table__
    rcols = ("security_id", "restriction_type", "start_date", "end_date", "announced_date", "source", "available_at")
    q = (select(func.count(), _sha(func.coalesce(_agg(r, rcols, ("security_id", "restriction_type", "start_date", "source")),
                                                 literal(""))))
         .where(and_(r.c.start_date < lo, or_(r.c.end_date.is_(None), r.c.end_date >= lo))))
    rows = session.execute(q).one()
    manifest["trading_restrictions_overlapping"] = {"before": f"{rows[0]}:{rows[1]}"}
    s = Security.__table__
    scols = ("id", "code", "market", "security_type", "status", "listed_date", "delisted_date")
    sec = session.execute(select(func.count(), _sha(_agg(s, scols, ("id",))))).one()
    manifest["securities"] = {"all": f"{sec[0]}:{sec[1]}"}
    overall = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    return {"period": [str(lo), str(end)], "lookback_days": LOOKBACK_DAYS, "sha256": overall, "manifest": manifest}
