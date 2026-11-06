"""The controlled data boundary for research: one repository, no connection, no raw SQL, no way to import around it.

Threat model, stated plainly. These tests prove that NORMAL code cannot use the wrong data by mistake: a research entry
gets a ResearchSession (never a Session), cannot reach a connection or the credentials by attribute or import, cannot run
raw SQL, cannot read a dataset nobody declared, and cannot be handed audit results. They do NOT isolate code in the same
Python process that goes out of its way; one test below records that on purpose.
"""
import ast
import logging
import os
import re

import pytest
from sqlalchemy import select, text

from aqt import capability as cap
from aqt.capability import DatasetNotAllowed, Purpose, ResearchSession, as_research_session, guarded
from aqt.data import pipeline
from aqt.db import session_scope
from aqt.models import DailyPrice, InstitutionalTrade, JobRun, Notification, Security, SystemLog
from aqt.research.dataview import DataView
from aqt.research.engine import Backtester, BacktestConfig, run_backtest
from aqt.research.strategies import MaTrendMomentum, Strategy

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(BACKEND, "aqt")


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    from aqt.jobs.runtime import set_state
    for d in synthetic_market.dates[:4]:
        pipeline.run_daily_update(engine, d, fetcher)
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                         "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "window": "2019-01-01..2099-12-31"})
    return synthetic_market


class _Probe(Strategy):
    """A strategy that tries every way it can think of to reach the database from inside the backtest."""
    code = "probe"

    def __init__(self):
        super().__init__()
        self.log = {}

    def is_decision_day(self, d, prev):
        return True

    def target_weights(self, view, holdings):
        s = view._s
        self.log["type"] = type(s).__name__
        for name in ("connection", "bind", "get_bind", "begin", "begin_nested", "commit", "rollback", "query", "info",
                     "invalidate", "close", "exec_driver_sql", "raw_connection", "execute_raw", "bind_mapper", "merge",
                     "delete", "refresh", "expunge", "no_autoflush", "identity_map", "dispatch"):
            try:
                getattr(s, name)
                self.log[name] = "REACHABLE"
            except AttributeError:
                self.log[name] = "refused"
        for label, stmt in (("text", text("select 1")), ("unknown_table", select(JobRun)),
                            ("other_unknown", select(SystemLog)), ("notifications", select(Notification)),
                            ("restricted", select(InstitutionalTrade))):
            try:
                s.execute(stmt)
                self.log[label] = "ALLOWED"
            except DatasetNotAllowed as e:
                self.log[label] = "PIT revision-time risk" if "PIT revision-time risk" in str(e) else str(e)
        return {}


def test_a_strategy_finds_no_connection_raw_sql_or_unknown_dataset(engine, market):
    strategy = _Probe()
    with session_scope(engine) as s:
        run_backtest(s, strategy, BacktestConfig(start=market.dates[0], end=market.dates[3]))
    assert strategy.log["type"] == "ResearchSession"
    for name, verdict in strategy.log.items():
        if name != "type":
            assert verdict in ("refused", "PIT revision-time risk"), (name, verdict)


def test_the_real_session_never_enters_research_code(engine, market):
    seen = []

    @guarded
    def entry(session, other=None, *, kw=None):
        seen.extend([type(session).__name__, type(kw).__name__])
    with session_scope(engine) as s:
        entry(s, kw=s)
        assert seen == ["ResearchSession", "ResearchSession"]
        assert type(DataView(s, market.dates[3])._s) is ResearchSession
        assert type(Backtester(s, MaTrendMomentum(), BacktestConfig(start=market.dates[0], end=market.dates[3])).s) is ResearchSession


def test_a_read_without_a_purpose_or_with_a_foreign_handle_fails_closed(engine):
    with session_scope(engine) as s:
        with pytest.raises(TypeError):
            ResearchSession(s)  # purpose is required
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            ResearchSession(s, purpose="research")
        for handle in (engine, engine.connect(), object(), None, "select 1"):
            with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
                as_research_session(handle)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            DataView(engine, None)
    with session_scope(engine) as s2:
        wrapped = as_research_session(s2)
        assert as_research_session(wrapped) is wrapped  # idempotent


@pytest.mark.parametrize("model", [JobRun, SystemLog, Notification])
def test_an_undeclared_dataset_fails_closed_like_a_restricted_one(engine, market, model):
    with session_scope(engine) as s:
        r = as_research_session(s)
        for call in (lambda: r.execute(select(model)), lambda: r.scalars(select(model)), lambda: r.scalar(select(model)),
                     lambda: r.get(model, 1)):
            with pytest.raises(DatasetNotAllowed, match="not on the research allowlist.*PIT revision-time risk"):
                call()


def test_research_writes_only_its_own_records(engine, market):
    with session_scope(engine) as s:
        r = as_research_session(s)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.execute(DailyPrice.__table__.delete())
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.add(DailyPrice(security_id=1, trade_date=market.dates[0]))
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.add(Security(code="x", name="x", market="TWSE"))
        assert r.scalar(select(DailyPrice.security_id).limit(1)) is not None  # reading prices is what research does


def test_audit_results_cannot_be_persisted_by_research(engine, market):
    from aqt.models import Strategy as StrategyRow
    rec = cap.AuditRecord(total_net=1)
    with session_scope(engine) as s:
        r = as_research_session(s)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.execute(select(DailyPrice).where(DailyPrice.security_id == rec), {"p": rec})
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.add(type("Carrier", (), {})())  # not a mapped research record
        row = StrategyRow(code="c", name="n", horizon="SWING", description="d")
        row.__dict__["hint"] = rec
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            r.add(row)


def test_same_process_code_that_goes_out_of_its_way_is_not_isolated__documented_limit(engine, market):
    """Threat class 2, recorded on purpose: Python cannot hide a private attribute from code that asks for it. The defence
    here is the import and syntax rules below plus review, and, for real isolation, a database role without the tables."""
    with session_scope(engine) as s:
        r = as_research_session(s)
        assert r._session is s  # a person writing this line has stopped being "normal code"


# ------------------------------------------------------------------ the import graph and the syntax of research code
RUNNERS = {"aqt.research.dry_run", "aqt.research.research_run"}  # command-line entries: they own the engine, research logic does not


def _modules():
    mods = {}
    for r, _, fs in os.walk(PKG):
        for f in fs:
            if f.endswith(".py"):
                p = os.path.join(r, f)
                m = os.path.relpath(p, BACKEND)[:-3].replace(os.sep, ".")
                mods[m[:-9] if m.endswith(".__init__") else m] = p
    return mods


def _imports(path, mod):
    tree = ast.parse(open(path, encoding="utf-8").read())
    pkg = mod if path.endswith("__init__.py") else mod.rsplit(".", 1)[0]
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                parts = pkg.split(".")[: len(pkg.split(".")) - (n.level - 1)]
                base = ".".join(parts + ([n.module] if n.module else []))
            out.add(base)
            out.update(base + "." + a.name for a in n.names)
    return out


def _closure(entries):
    mods = _modules()
    graph = {m: {i for i in _imports(p, m) if i in mods} for m, p in mods.items()}
    seen, parent, stack = set(), {}, [(e, None) for e in entries if e in mods]
    while stack:
        m, par = stack.pop()
        if m in seen:
            continue
        seen.add(m)
        parent[m] = par
        stack += [(i, m) for i in graph[m] if i not in seen]
    return seen, parent


def _research_entries():
    mods = _modules()
    logic = [m for m in mods if m.startswith("aqt.research") and m not in RUNNERS]
    return logic + ["aqt.data.universe", "aqt.data.tradability", "aqt.data.fundamentals", "aqt.data.observed"]


def _audit_modules():
    out = set()
    for m, p in _modules().items():
        if re.search(r"^@audit_only", open(p, encoding="utf-8").read(), re.M):
            out.add(m)
    return out


FORBIDDEN_FOR_RESEARCH = {"aqt.db", "aqt.config", "aqt.cli", "aqt.api", "aqt.api.main", "aqt.jobs", "aqt.jobs.runtime",
                          "aqt.jobs.scheduler", "aqt.data.pipeline", "aqt.data.repository", "aqt.data.http",
                          "aqt.data.events", "aqt.data.quality", "aqt.data.quality_review", "aqt.data.integrity",
                          "aqt.data.backfill", "aqt.data.reconcile", "aqt.table_audit", "aqt.indicators.compute"}


def test_research_cannot_import_the_database_the_configuration_ingestion_or_an_audit_module():
    seen, parent = _closure(_research_entries())
    bad = (seen & (FORBIDDEN_FOR_RESEARCH | _audit_modules())) - {"aqt.capability"}
    chains = {}
    for b in bad:
        c, chain = b, []
        while c:
            chain.append(c)
            c = parent[c]
        chains[b] = " <- ".join(chain)
    assert not bad, chains
    assert "aqt.research.dataview" in seen and "aqt.models" in seen  # the closure is really being walked


def test_only_the_runners_own_the_engine_and_the_settings():
    owners = {m for m, p in _modules().items() if m.startswith("aqt.research")
              and _imports(p, m) & {"aqt.db", "aqt.config"}}
    assert owners <= RUNNERS, owners - RUNNERS


def test_the_api_does_not_reach_research_and_research_does_not_reach_the_api():
    api, _ = _closure(["aqt.api.main"])
    assert not {m for m in api if m.startswith("aqt.research")}, "the API must not run or serve research"
    research, _ = _closure(_research_entries())
    assert not {m for m in research if m.startswith("aqt.api")}


_BAD_NAMES = {"create_engine", "exec_driver_sql", "raw_connection", "dbapi_connection", "get_bind", "psycopg",
              "psycopg2", "getenv", "environ", "subprocess", "socket", "ctypes", "importlib", "__import__", "eval", "exec",
              "builtins", "gc", "marshal"}  # a normal research module needs none of these
_BAD_ATTRS = {"connection", "bind", "get_bind", "exec_driver_sql", "raw_connection", "dbapi_connection", "environ",
              "getenv", "_session", "cursor"}


def test_research_modules_contain_no_driver_engine_environment_or_raw_sql_syntax():
    seen, _ = _closure(_research_entries())
    mods = _modules()
    problems = []
    for m in sorted(seen):
        if m in ("aqt.capability",):  # the guard itself builds the wrapper
            continue
        tree = ast.parse(open(mods[m], encoding="utf-8").read())
        for n in ast.walk(tree):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in n.names] + ([n.module] if isinstance(n, ast.ImportFrom) and n.module else [])
                for name in names:
                    if name.split(".")[0] in _BAD_NAMES or name in ("text", "sqlalchemy.text"):
                        problems.append(f"{m}:{n.lineno} imports {name}")
            elif isinstance(n, ast.Attribute) and n.attr in _BAD_ATTRS:
                problems.append(f"{m}:{n.lineno} .{n.attr}")
            elif isinstance(n, ast.Name) and n.id in _BAD_NAMES:
                problems.append(f"{m}:{n.lineno} {n.id}")
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("execute", "scalars", "scalar") \
                    and n.args and isinstance(n.args[0], (ast.Constant, ast.JoinedStr)):
                problems.append(f"{m}:{n.lineno} {n.func.attr}() with a literal string")
    assert problems == []


def test_no_research_command_builds_its_own_connection():
    for m, p in _modules().items():
        if m.startswith("aqt.research") and m not in RUNNERS:
            assert "session_scope" not in open(p, encoding="utf-8").read(), m


# ------------------------------------------------------------------ separate credentials
def test_research_commands_use_the_research_login_when_one_is_configured(monkeypatch):
    from aqt import db
    from aqt.config import Settings

    class S(Settings):
        pass
    monkeypatch.setattr(db, "get_settings", lambda: S(research_database_url="postgresql+psycopg://aqt_research:x@h:5432/aqt"))
    assert db.research_engine().url.username == "aqt_research"


def test_without_a_research_login_the_fallback_is_loud(monkeypatch, caplog):
    from aqt import db
    from aqt.config import Settings
    monkeypatch.setattr(db, "get_settings", lambda: Settings(research_database_url=None))
    logger = logging.getLogger("aqt")
    logger.addHandler(caplog.handler)
    try:
        db.research_engine()
    finally:
        logger.removeHandler(caplog.handler)
    assert "application-level only" in caplog.text


def test_the_proposed_research_role_never_grants_the_restricted_tables():
    sql = open(os.path.join(BACKEND, "ops", "research_role.sql"), encoding="utf-8").read()
    code = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    for table in cap.RESTRICTED_TABLES:
        assert not re.search(rf"GRANT[^;]*\b{table}\b", code, re.I | re.S)
    granted = set(re.findall(r"[a-z_]+", " ".join(re.findall(r"GRANT SELECT ON(.*?)TO aqt_research", code, re.S))))
    assert cap.RESEARCH_READ_TABLES <= granted
    written = set(re.findall(r"[a-z_]+", " ".join(re.findall(r"GRANT INSERT ON(.*?)TO aqt_research", code, re.S))))
    assert written == set(cap.RESEARCH_WRITE_TABLES)
    assert "GRANT UPDATE" not in code.upper() and "GRANT DELETE" not in code.upper()  # append-only records


def test_the_research_allowlist_holds_no_restricted_table_and_no_ingest_or_audit_data():
    assert not (cap.RESEARCH_READ_TABLES & set(cap.RESTRICTED_TABLES))
    assert not (cap.RESEARCH_READ_TABLES & {"job_runs", "system_logs", "notifications", "data_source_status", "llm_calls"})
    assert cap.RESEARCH_WRITE_TABLES <= cap.RESEARCH_READ_TABLES


def test_universe_thresholds_do_not_come_from_the_environment():
    from aqt.config import Settings
    assert not hasattr(Settings(), "min_price_twd") and not hasattr(Settings(), "min_avg_turnover_twd")
    from aqt.data import universe_rules
    assert universe_rules.MIN_PRICE_TWD == 10.0 and universe_rules.MIN_AVG_TURNOVER_TWD == 10_000_000.0


# ------------------------------------------------------------------ audit results stay out of research, end to end
def test_audit_results_are_not_copyable_inside_research():
    import copy
    import pickle
    for rec in (cap.AuditRecord(a=1), cap.AuditList([1])):
        assert copy.deepcopy(rec) == rec and pickle.loads(pickle.dumps(rec)) == rec  # fine for the auditor
        with cap.research_guard():
            for fn in (copy.copy, copy.deepcopy, pickle.dumps):
                with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
                    fn(rec)


def test_real_audit_services_feed_nothing_into_research(engine, market, tmp_path):
    from aqt.data import quality
    from aqt.data.integrity import run_integrity_check
    with session_scope(engine) as s:
        results = {"integrity": run_integrity_check(engine, market.dates[0], market.dates[3], str(tmp_path), sha_sample=1),
                   "quality": quality.check_institutional(s, market.dates[0])}
        from aqt.jobs.runtime import set_state  # the integrity check rewrote the readiness record for its short window
        set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                             "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                             "window": "2019-01-01..2099-12-31"})
        cfg = BacktestConfig(start=market.dates[0], end=market.dates[3])
        for name, res in results.items():
            assert isinstance(res, (cap.AuditRecord, cap.AuditList)), name
            for sink in (lambda r=res: run_backtest(s, MaTrendMomentum(params={"hint": r}), cfg),
                         lambda r=res: guarded(lambda x: x)(r),
                         lambda r=res: as_research_session(s).execute(select(DailyPrice).where(DailyPrice.security_id == 1), {"x": r})):
                with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
                    sink()
