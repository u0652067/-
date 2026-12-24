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

Research reads go through `ResearchSession`, the capability-aware repository handed to every research entry point
(@guarded wraps any Session argument; DataView and Backtester wrap theirs). It exposes execute/scalars/scalar/get/add/
add_all/flush and nothing else: no connection, bind, driver cursor, raw SQL, commit or query object. Each statement must be
built from mapped tables on the research allowlist, so an unknown dataset fails closed like a restricted one. Research
code also cannot import the database or the configuration (checked on the import graph by a test), so the connection
credentials are not reachable by normal imports.

Threat model: this protects against normal code using the wrong data by mistake. It does not isolate code in the same
Python process that goes out of its way (reading a private attribute, `gc`, `ctypes`). That needs a separate process or
a database role without the tables (`backend/ops/research_role.sql`, a proposal, not applied).

HARD LIMIT: code that is not trusted must not run in the same process as a Session. `ResearchSession._session` is an
ordinary private attribute, and from it a connection, the bind and every table are reachable; `gc`, `ctypes` and the
environment are reachable as well. Normal strategy code written in this repository and reviewed is the supported case.
Strategy code from outside (a plugin, generated code, anything not reviewed) needs a separate runner process that holds
no application credentials and talks to a controlled proxy (minimal design: docs of the review package,
THREAT_MODEL "Minimal design of a separate runner"). Until that exists, no document may call this boundary protection
against such code.

Research reads of raw_payloads and data_quality_issues have no generic door either: raw_payloads can hold original
responses of the restricted datasets, quality issues can be derived from them. Research gets
`ResearchSession.observed_payloads` (two reviewed datasets, the fetched_at cutoff applied inside) and `quality_view()`
(declared datasets only, known_at/effective_at applied inside). Anything else is refused.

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

    def __reduce_ex__(self, protocol):  # copy.copy, deepcopy and pickle: never inside research
        if _RESEARCH.get():
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        return super().__reduce_ex__(protocol)


class AuditList(list):
    """A normal list for audit callers, marked so that research entry points refuse it."""

    def __reduce_ex__(self, protocol):
        if _RESEARCH.get():
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        return super().__reduce_ex__(protocol)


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


class Purpose(str, enum.Enum):
    RESEARCH = "research"


# tables a research entry may read (by table name; a name that has no table yet is harmless)
RESEARCH_READ_TABLES = frozenset({
    "daily_prices", "technical_indicators", "securities", "corporate_actions", "trading_restrictions",
    "market_indices", "trading_calendar", "financial_statements", "system_state",
    # NOT here on purpose: raw_payloads (may hold the original responses of the restricted datasets) and
    # data_quality_issues (may be derived from them). Both are reachable only through the narrow, reviewed
    # interfaces below: ResearchSession.observed_payloads / raw_payload_marker and quality_view().
    "backtest_runs", "backtest_trades", "backtest_run_invalidations", "strategies", "strategy_versions",
    "strategy_stage_changes", "research_proposals", "market_regimes", "factor_studies",
})
# tables a research entry may write: its own records, all append-only
RESEARCH_WRITE_TABLES = frozenset({
    "backtest_runs", "backtest_trades", "strategies", "strategy_versions", "strategy_stage_changes",
    "research_proposals", "factor_studies", "market_regimes",
})


# raw_payloads: the only datasets research may read, with the source that fetched them. The newest version of each
# day fetched at or before the decision time, nothing else (observed.institutional_as_observed is the user).
OBSERVED_DATASETS = {"twse_institutional": "twse", "tpex_institutional": "tpex"}

# data_quality_issues provenance. An issue is visible to research only if its `dataset` is declared here as NOT
# derived from a restricted table, and (when a decision time is given) it was both known and in effect by then.
# Issues about institutional_trades/margin_trades/valuations are checks on revisable data: a flag raised after a
# revision must not touch an earlier decision, and the table has no column that says which version it was derived
# from, so the whole class is invisible to research until it carries that provenance (proposal: 0005b).
RESEARCH_QUALITY_DATASETS = frozenset({"daily_prices", "corporate_actions", "trading_restrictions", "market_indices"})
_VIEW_TOKEN = object()


def require_cutoff(value, what: str):
    """A research read of revisable data needs a decision time: a timezone-aware datetime, never None or a naive one.
    A missing cutoff must not mean 'everything, including what was learned later'."""
    if value is None or not isinstance(value, _dt.datetime) or value.tzinfo is None:
        raise DatasetNotAllowed(f"{what} needs a timezone-aware decision time (got {value!r}): PIT revision-time risk "
                                "(a missing or naive cutoff would let later or revised data into an earlier decision)")
    return value


def require_range(since, as_of, what: str):
    """A research read of a stored response needs the data-date range it is about: `since` and `as_of` are plain dates (not
    datetimes, not strings, not None) and `since < as_of`. The range is data_date > since AND data_date <= as_of."""
    for name, v in (("since", since), ("as_of", as_of)):
        if v is None or not isinstance(v, _dt.date) or isinstance(v, _dt.datetime):
            raise DatasetNotAllowed(f"{what} needs a date for {name} (got {v!r}): PIT revision-time risk (a missing or "
                                    "mistyped data-date range would stand for the whole history, including the future)")
    if not since < as_of:
        raise DatasetNotAllowed(f"{what} needs since < as_of (got since={since}, as_of={as_of}): PIT revision-time risk "
                                "(an empty or reversed range is refused, not guessed)")
    return since, as_of


def quality_view(known_at):
    """The only way research reads data_quality_issues: a subquery with the provenance rule applied inside it.
    `known_at` is required: only issues known AND in effect by then, from declared datasets, are visible."""
    from sqlalchemy import select
    from aqt.models import DataQualityIssue
    require_cutoff(known_at, "quality_view")
    t = DataQualityIssue.__table__
    q = select(t).where(t.c.dataset.in_(sorted(RESEARCH_QUALITY_DATASETS)),
                        t.c.known_at <= known_at, t.c.effective_at <= known_at)
    sub = q.subquery("research_quality_issues")
    sub._aqt_research_view = _VIEW_TOKEN
    return sub


def _walk(node):
    """Like visitors.iterate, but a view built by quality_view() is one opaque, already-reviewed node."""
    yield node
    if getattr(node, "_aqt_research_view", None) is _VIEW_TOKEN:
        return
    for child in node.get_children():
        yield from _walk(child)


# Tables research may never read directly. This set is checked BEFORE the allowlist and wins over it: adding a name to
# RESEARCH_READ_TABLES does not open it (a test also fails if the two sets overlap). Reopening one of these needs a
# new narrow interface and a review, not a one-word change.
#   raw_payloads       original responses of the restricted datasets -> ResearchSession.observed_payloads only
#   data_quality_issues derived from them, no provenance column      -> quality_view() only
RESEARCH_FORBIDDEN_TABLES = frozenset(RESTRICTED_TABLES) | {"raw_payloads", "data_quality_issues"}


def _tables_of(clause) -> tuple[set[str], bool]:
    names, raw = set(), False
    if isinstance(clause, (str, bytes)):
        return names, True
    for node in _walk(clause):
        if isinstance(node, TextClause):
            raw = True
        elif isinstance(node, TableClause):
            names.add((node.name or "").lower())
        elif isinstance(node, ColumnClause) and getattr(node, "is_literal", False):
            if not _TRIVIAL_LITERAL.match(str(node.name)):
                raw = True
        elif type(node).__module__.startswith("sqlalchemy.sql.ddl") or type(node).__name__ == "DDL":
            raw = True
    return names, raw


def _refuse_unknown(table: str) -> str:
    return (f"{table} is not on the research allowlist: PIT revision-time risk (a dataset nobody declared for research "
            "fails closed). Add it to RESEARCH_READ_TABLES on purpose, with a review.")


class ResearchSession:
    """The only handle research code gets. Wraps a Session; nothing else of it is reachable by attribute."""
    __slots__ = ("_session", "_purpose")

    def __init__(self, session, *, purpose: Purpose):
        if purpose is not Purpose.RESEARCH:
            raise DatasetNotAllowed("a read without a declared purpose fails closed: PIT revision-time risk")
        object.__setattr__(self, "_session", session)
        object.__setattr__(self, "_purpose", purpose)

    def __setattr__(self, name, value):
        raise AttributeError("ResearchSession is read-only")

    def _check(self, statement, params=None, write=False) -> None:
        if _carries_audit(params):
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        names, raw = _tables_of(statement)
        if raw:
            raise DatasetNotAllowed(raw_refusal())
        for name in sorted(names):
            if name in RESTRICTED_TABLES:
                raise DatasetNotAllowed(refusal(name))
            if name in RESEARCH_FORBIDDEN_TABLES:  # wins over the allowlist
                raise DatasetNotAllowed(f"{name} is not on the research allowlist (a forbidden table: the allowlist cannot "
                                        "open it): PIT revision-time risk. Use the narrow interface "
                                        "(observed_payloads / quality_view).")
            if name not in RESEARCH_READ_TABLES:
                raise DatasetNotAllowed(_refuse_unknown(name))
        if write or getattr(statement, "is_dml", False):
            for name in sorted(names):
                if name not in RESEARCH_WRITE_TABLES:
                    raise DatasetNotAllowed(f"{name} may not be written by research: PIT revision-time risk "
                                            "(research writes only its own append-only records)")

    def execute(self, statement, params=None):
        self._check(statement, params)
        return self._session.execute(statement, params)

    def scalars(self, statement, params=None):
        self._check(statement, params)
        return self._session.scalars(statement, params)

    def scalar(self, statement, params=None):
        self._check(statement, params)
        return self._session.scalar(statement, params)

    def get(self, entity, ident, **kw):
        name = getattr(getattr(entity, "__table__", None), "name", None)
        if name is None:
            raise DatasetNotAllowed(raw_refusal())
        self._check(entity.__table__)
        return self._session.get(entity, ident, **kw)

    def add(self, obj):
        self._check_object(obj)
        return self._session.add(obj)

    def add_all(self, objs):
        objs = list(objs)
        for o in objs:
            self._check_object(o)
        return self._session.add_all(objs)

    def _check_object(self, obj) -> None:
        if _carries_audit(vars(obj)):
            raise DatasetNotAllowed(AUDIT_REFUSAL)
        table = getattr(type(obj), "__table__", None)
        if table is None or table.name not in RESEARCH_WRITE_TABLES:
            raise DatasetNotAllowed(f"{type(obj).__name__} may not be written by research: PIT revision-time risk")

    def flush(self):
        return self._session.flush()

    def observed_payloads(self, dataset: str, *, since, as_of, decision_at):
        """The newest stored response of each day for one reviewed dataset, fetched at or before `decision_at`.
        Nothing else of raw_payloads is reachable: a different dataset, a missing or naive cutoff, or any other
        shape of read is refused. The cutoff is applied here, not by the caller."""
        from sqlalchemy import select
        from sqlalchemy.dialects.postgresql import distinct_on
        from aqt.models import RawPayload
        if dataset not in OBSERVED_DATASETS:
            raise DatasetNotAllowed(f"raw_payloads dataset {dataset!r} may not be read by research: PIT revision-time "
                                    f"risk (only {sorted(OBSERVED_DATASETS)} through the observed-data path)")
        require_cutoff(decision_at, "observed_payloads")
        require_range(since, as_of, "observed_payloads")
        q = (select(RawPayload.id, RawPayload.data_date, RawPayload.fetched_at, RawPayload.content_gz, RawPayload.sha256)
             .where(RawPayload.source == OBSERVED_DATASETS[dataset], RawPayload.dataset == dataset,
                    RawPayload.data_date > since, RawPayload.data_date <= as_of,
                    RawPayload.fetched_at <= decision_at, RawPayload.http_status == 200,
                    RawPayload.parse_status == "OK")
             .ext(distinct_on(RawPayload.data_date))
             .order_by(RawPayload.data_date, RawPayload.fetched_at.desc(), RawPayload.id.desc()))
        return self._session.execute(q).all()

    def raw_payload_marker(self, decision_at, since, as_of):
        """Highest id among exactly the payloads observed_payloads(dataset, since=, as_of=, decision_at=) could return for
        either dataset: data_date > since AND data_date <= as_of, the two whitelisted datasets and sources, fetched_at <=
        decision_at, status 200, parsed OK. A data-version marker for run records: a number, never content. Same contract as
        observed_payloads: all three arguments are required. A payload fetched or revised later, or about a date outside the
        window, never changes the marker of an earlier decision window."""
        from sqlalchemy import and_, func, or_, select
        from aqt.models import RawPayload
        require_cutoff(decision_at, "raw_payload_marker")
        require_range(since, as_of, "raw_payload_marker")
        scope = or_(*[and_(RawPayload.dataset == d, RawPayload.source == src) for d, src in sorted(OBSERVED_DATASETS.items())])
        return self._session.scalar(select(func.max(RawPayload.id)).where(
            scope, RawPayload.data_date > since, RawPayload.data_date <= as_of,
            RawPayload.fetched_at <= decision_at, RawPayload.http_status == 200, RawPayload.parse_status == "OK"))

    def __repr__(self):
        return "ResearchSession(<capability-aware repository: no connection, bind or raw SQL>)"


def as_research_session(session):
    """Idempotent. Anything that is neither a Session nor already wrapped is refused."""
    from sqlalchemy.orm import Session
    if isinstance(session, ResearchSession):
        return session
    if isinstance(session, Session):
        return ResearchSession(session, purpose=Purpose.RESEARCH)
    raise DatasetNotAllowed("research needs a ResearchSession: PIT revision-time risk (no other data handle is accepted)")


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
        from sqlalchemy.orm import Session  # a real Session never enters research code: it gets the repository
        a = tuple(ResearchSession(x, purpose=Purpose.RESEARCH) if isinstance(x, Session) else x for x in a)
        k = {n: (ResearchSession(x, purpose=Purpose.RESEARCH) if isinstance(x, Session) else x) for n, x in k.items()}
        with research_guard():
            return fn(*a, **k)
    run.research_guarded = True
    return run
