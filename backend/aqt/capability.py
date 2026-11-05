"""Single source of truth for reading the rule-timed tables. Default: refused, for every query in this process.

institutional_trades, margin_trades and valuations carry a fixed available_at and keep only the latest version, so
they cannot prove what was known at a decision time. The listener below sees every SQL statement on every engine,
so code that was never marked is refused too. A statement naming these tables runs only when:

  * no research entry point is active, and
  * the caller holds a capability below that covers the table.

A capability grants an operation, never a research input: inside `research_guard` nothing can unlock these tables.

AUDIT_ONLY is for verification code (quality, integrity, reconcile, table audit), which has to read the raw tables to
check them. What it reads stays out of research: an `@audit_only` function refuses to run inside research, its dict result
is an `AuditRecord`, and `AuditOnly` is an opaque carrier. A research entry point refuses either one, also nested in its
arguments. A value already copied out of them cannot be tracked, so research code also may not import the audit modules
(checked by a test).
"""
import dataclasses
import functools
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.engine import Engine

RESTRICTED_TABLES = {
    "institutional_trades": "revised after the fixed 16:30 rule time; only the last version is stored",
    "margin_trades": "fixed 21:30 rule time; real publication time is not observed",
    "valuations": "fixed 17:30 rule time; real publication time is not observed",
}
_ALL = frozenset(RESTRICTED_TABLES)
CAPABILITIES: dict[str, frozenset] = {
    "MIGRATION": _ALL,  # alembic
    "INGEST": _ALL,  # pipeline writing what the source published
    "AUDIT_ONLY": _ALL,  # verification of the data itself: quality, integrity, reconcile, table audit. Never research
    "OPERATIONS_METADATA": frozenset({"institutional_trades"}),  # API date range and row count, no values
    "DISPLAY": frozenset({"institutional_trades"}),  # API display, labelled not for research
}
_RESEARCH: ContextVar[bool] = ContextVar("aqt_research_guard", default=False)
_HELD: ContextVar[frozenset] = ContextVar("aqt_capability", default=frozenset())
_SQL = re.compile(r"\b(" + "|".join(RESTRICTED_TABLES) + r")\b")


log = logging.getLogger("aqt.capability")


class DatasetNotAllowed(RuntimeError):
    pass


def refusal(table: str) -> str:
    return (f"{table} is not allowed: PIT revision-time risk ({RESTRICTED_TABLES[table]}). "
            "It cannot prove what was known at the decision time.")


def check_statement(statement: str) -> None:
    for table in sorted(set(_SQL.findall(statement))):
        if _RESEARCH.get() or table not in _HELD.get():
            raise DatasetNotAllowed(refusal(table))


@event.listens_for(Engine, "before_cursor_execute")
def _refuse_restricted(conn, cursor, statement, parameters, context, executemany):
    check_statement(statement)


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


AUDIT_REFUSAL = "AUDIT_ONLY data cannot enter research: PIT revision-time risk (it cannot prove what was known when)."


class AuditRecord(dict):
    """A normal dict for audit callers, marked so that research entry points refuse it."""


def _carries_audit(x, depth: int = 4) -> bool:
    if isinstance(x, (AuditOnly, AuditRecord)):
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


def audit_only(fn):
    """Marks a verification entry point: refused inside research, even when it never touches SQL."""
    @functools.wraps(fn)
    def run(*a, **k):
        if _RESEARCH.get():
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        with capability("AUDIT_ONLY"):
            out = fn(*a, **k)
        return AuditRecord(out) if type(out) is dict else out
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
