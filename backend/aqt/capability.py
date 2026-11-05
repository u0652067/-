"""Single source of truth for reading the rule-timed datasets.

institutional_trades, margin_trades and valuations carry a fixed available_at and keep only the latest version, so
they cannot prove what was known at a decision time. They are `Dataset`s, identified by the table objects of the
statement being executed: the listener walks the SQLAlchemy construct, so spacing, upper case, aliases, subqueries,
joins, CTEs or extra conditions change nothing. No SQL text is ever searched for names.

What the listener does with a statement (every engine, every session, whoever wrote the code):

  inside a research entry point (@guarded)
      * a restricted dataset            -> refused, whatever capability is held
      * raw SQL (text(), exec_driver_sql, driver cursors without a compiled construct, DDL, literal fragments)
                                         -> refused: a statement that cannot be classified fails closed
  outside research
      * a restricted dataset            -> allowed only while a capability covers that dataset
      * raw SQL                         -> NOT classified here (the residual gap, see below)

A capability grants an operation, never a research input. Restricted data is read through a small set of controlled
services: ingestion (`INGEST`), the API (`DISPLAY`, `OPERATIONS_METADATA`) and audit services (`@audit_only`).

AUDIT services check the data itself (quality, integrity, reconcile, table audit). They refuse to run inside research,
may return only summary values (numbers, strings, dates, hashes, flags, nested lists and dicts of those), and mark what
they return (`AuditRecord`, `AuditList`) so research entry points refuse it as an argument, nested or not. Python cannot
stop code outside these services from copying a value into a plain object, so the limit is: restricted data leaves the
process boundary of an audit service only as summaries, and the modules allowed to open these datasets are fixed and
checked by tests.

Residual trust boundary (documented in the review package): raw SQL outside a research entry, raw driver cursors, a
person with database access, and a plain copy made by code that is allowed to hold audit results.
"""
import dataclasses
import datetime as _dt
import decimal
import enum
import functools
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.sql import visitors
from sqlalchemy.sql.elements import ColumnClause, TextClause
from sqlalchemy.sql.selectable import TableClause

log = logging.getLogger("aqt.capability")


class Dataset(str, enum.Enum):
    INSTITUTIONAL_TRADES = "institutional_trades"
    MARGIN_TRADES = "margin_trades"
    VALUATIONS = "valuations"


RESTRICTED_TABLES = {
    Dataset.INSTITUTIONAL_TRADES.value: "revised after the fixed 16:30 rule time; only the last version is stored",
    Dataset.MARGIN_TRADES.value: "fixed 21:30 rule time; real publication time is not observed",
    Dataset.VALUATIONS.value: "fixed 17:30 rule time; real publication time is not observed",
}
_ALL = frozenset(Dataset)
CAPABILITIES: dict[str, frozenset] = {
    "MIGRATION": _ALL,  # alembic
    "INGEST": _ALL,  # the pipeline writing what the source published
    "AUDIT_ONLY": _ALL,  # only through @audit_only services
    "OPERATIONS_METADATA": frozenset({Dataset.INSTITUTIONAL_TRADES}),  # API date range and row count
    "DISPLAY": frozenset({Dataset.INSTITUTIONAL_TRADES}),  # API display, labelled not for research
}
_RESEARCH: ContextVar[bool] = ContextVar("aqt_research_guard", default=False)
_HELD: ContextVar[frozenset] = ContextVar("aqt_capability", default=frozenset())
_TRIVIAL_LITERAL = re.compile(r"^(\*|\d+|[A-Za-z_][A-Za-z0-9_]*)$")  # what ORM internals emit, e.g. count(*)


class DatasetNotAllowed(RuntimeError):
    pass


AUDIT_REFUSAL = "AUDIT_ONLY data cannot enter research: PIT revision-time risk (it cannot prove what was known when)."


def refusal(table: str) -> str:
    return (f"{table} is not allowed: PIT revision-time risk ({RESTRICTED_TABLES[table]}). "
            "It cannot prove what was known at the decision time.")


def raw_refusal() -> str:
    return ("raw SQL is not allowed inside a research entry point: PIT revision-time risk (a statement that cannot be "
            "classified by its table objects fails closed). Use SQLAlchemy constructs on mapped tables.")


def classify(clause) -> tuple[set[str], bool]:
    """(restricted dataset names found in the construct, whether any part cannot be classified)."""
    if isinstance(clause, (str, bytes)):
        return set(), True
    found, raw = set(), False
    for node in visitors.iterate(clause):
        if isinstance(node, TextClause):
            raw = True
        elif isinstance(node, TableClause):  # Table is a TableClause; table("x") too
            name = (node.name or "").lower()
            if name in RESTRICTED_TABLES:
                found.add(name)
        elif isinstance(node, ColumnClause) and getattr(node, "is_literal", False):
            if not _TRIVIAL_LITERAL.match(str(node.name)):
                raw = True
        elif type(node).__module__.startswith("sqlalchemy.sql.ddl") or type(node).__name__ in ("DDL",):
            raw = True
    return found, raw


def check_construct(clause) -> None:
    found, raw = classify(clause)
    research = _RESEARCH.get()
    if research and raw:
        raise DatasetNotAllowed(raw_refusal())
    for table in sorted(found):
        if research or Dataset(table) not in _HELD.get():
            raise DatasetNotAllowed(refusal(table))


@event.listens_for(Engine, "before_execute")
def _before_execute(conn, clauseelement, multiparams, params, execution_options):
    check_construct(clauseelement)


@event.listens_for(Engine, "before_cursor_execute")
def _before_cursor(conn, cursor, statement, parameters, context, executemany):
    # a statement that reaches the driver without a compiled construct was never classified
    if _RESEARCH.get() and getattr(context, "compiled", None) is None:
        raise DatasetNotAllowed(raw_refusal())


@contextmanager
def capability(name: str):
    token = _HELD.set(_HELD.get() | CAPABILITIES[name])  # an unknown name is a KeyError: there is no default grant
    if name == "AUDIT_ONLY":
        log.warning("AUDIT_ONLY read, not a research input: PIT revision-time risk stays with this data")
    try:
        yield
    finally:
        _HELD.reset(token)


@contextmanager
def research_guard():
    token = _RESEARCH.set(True)
    try:
        yield
    finally:
        _RESEARCH.reset(token)


class AuditOnly:
    """Opaque result of an audit read. It cannot be iterated, indexed or serialized, only opened outside research."""
    __slots__ = ("_value",)

    def __init__(self, value):
        object.__setattr__(self, "_value", value)

    def for_audit(self):
        if _RESEARCH.get():
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        return object.__getattribute__(self, "_value")

    def __reduce__(self):
        raise DatasetNotAllowed(AUDIT_REFUSAL)

    def __repr__(self):
        return "AuditOnly(<hidden: not a research input>)"


class AuditRecord(dict):
    """A normal dict for audit callers, marked so that research entry points refuse it."""


class AuditList(list):
    """A normal list for audit callers, marked so that research entry points refuse it."""


def _carries_audit(x, depth: int = 4) -> bool:
    if isinstance(x, (AuditOnly, AuditRecord, AuditList)):
        return True
    if depth == 0:
        return False
    if isinstance(x, dict):
        return any(_carries_audit(v, depth - 1) for v in x.values())
    if isinstance(x, (list, tuple, set, frozenset)):
        return any(_carries_audit(v, depth - 1) for v in x)
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return any(_carries_audit(getattr(x, f.name), depth - 1) for f in dataclasses.fields(x))
    if type(x).__module__.startswith("aqt.") and hasattr(x, "__dict__"):  # e.g. Backtester holding a strategy
        return any(_carries_audit(v, depth - 1) for v in vars(x).values())
    return False


_SCALARS = (type(None), bool, int, float, str, decimal.Decimal, _dt.date, _dt.datetime, _dt.time, _dt.timedelta)


def assert_summary(x, path: str = "result", depth: int = 8) -> None:
    """An audit service may return summaries only: scalars and plain containers (and aqt dataclasses of them).
    Rows, DataFrames, arrays, ORM objects, results, sessions, connections and callables (reusable query handles) are
    refused, so raw restricted data cannot leave the service in a form that is easy to reuse."""
    if depth == 0:
        raise TypeError(f"audit result too deeply nested at {path}")
    if isinstance(x, _SCALARS):
        return
    if isinstance(x, dict):
        for k, v in x.items():
            if not isinstance(k, (str, int)):
                raise TypeError(f"audit result key {k!r} at {path} is not a plain key")
            assert_summary(v, f"{path}[{k!r}]", depth - 1)
        return
    if type(x) in (list, tuple, set, frozenset, AuditList, AuditRecord):
        for i, v in enumerate(x.values() if isinstance(x, dict) else x):
            assert_summary(v, f"{path}[{i}]", depth - 1)
        return
    if dataclasses.is_dataclass(x) and not isinstance(x, type) and type(x).__module__.startswith("aqt."):
        for f in dataclasses.fields(x):
            assert_summary(getattr(x, f.name), f"{path}.{f.name}", depth - 1)
        return
    raise TypeError(f"audit services return summaries only: {type(x).__module__}.{type(x).__name__} at {path} "
                    "is not allowed (rows, frames, arrays, ORM objects, results and query handles stay inside)")


def audit_only(fn):
    """A controlled audit service: refused inside research, summary-only result, result marked for research entries."""
    @functools.wraps(fn)
    def run(*a, **k):
        if _RESEARCH.get():
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        with capability("AUDIT_ONLY"):
            out = fn(*a, **k)
        assert_summary(out)
        if type(out) is dict:
            return AuditRecord(out)
        if type(out) is list:
            return AuditList(out)
        return out
    run.audit_only = True
    return run


def guarded(fn):
    """Marks a research entry point: no capability works inside it, not even one held by a caller."""
    @functools.wraps(fn)
    def run(*a, **k):
        if any(_carries_audit(x) for x in (*a, *k.values())):
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        with research_guard():
            return fn(*a, **k)
    run.research_guarded = True
    return run
