"""INTEGRATION ONLY (PR #8 research commands, PR #9 reconcile-job): direct tests of the command-line entries through
`aqt.cli.main`, not through the functions behind them.

  * factor-study and research-registry must build their handle with a research purpose (ResearchSession), refuse
    restricted data, raw_payloads, data_quality_issues, unknown tables and raw SQL, refuse an audit result as a parameter, and
    open their session with research_engine() (never the application engine)
  * reconcile-job is an audit service: it runs only outside research, with the application engine and never a research
    session, and its output is a summary that carries no AuditOnly object

SYNTHETIC data only.
"""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine

from aqt import capability as cap
from aqt import cli
from aqt import db as aqt_db
from aqt.capability import AuditRecord, DatasetNotAllowed, Purpose, assert_summary, research_guard
from aqt.data import pipeline, reconcile
from aqt.db import session_scope
from aqt.jobs.runtime import set_state
from aqt.models import (DailyPrice, DataQualityIssue, InstitutionalTrade, JobRun, MarginTrade, RawPayload,
                        Valuation)
from aqt.research import factors, registry
from aqt.research import engine as research_engine_module

READY = {"technical_backtest_ready": True, "fundamental_backtest_ready": False, "coverage_complete": True,
         "quality_status": "REVIEWED_WITH_EXCLUSIONS", "window": "2019-01-01..2099-12-31"}


class _Stop(Exception):
    pass


@pytest.fixture()
def small(engine, fetcher, synthetic_market):
    for d in synthetic_market.dates[:4]:
        pipeline.run_daily_update(engine, d, fetcher)
    set_state(engine, "data_readiness", READY)
    return synthetic_market


@pytest.fixture()
def spy_research_engine(monkeypatch):
    calls = []
    real = aqt_db.research_engine

    def spy():
        calls.append(1)
        return real()
    monkeypatch.setattr(aqt_db, "research_engine", spy)
    return calls


def _probe(session) -> dict:
    out = {"type": type(session).__name__, "purpose": getattr(session, "_purpose", None)}
    cases = (("institutional", select(InstitutionalTrade)), ("margin", select(MarginTrade)), ("valuation", select(Valuation)),
             ("raw_payloads", select(RawPayload)), ("quality_issues", select(DataQualityIssue)), ("unknown_table", select(JobRun)),
             ("raw_sql", text("select 1")))
    for label, stmt in cases:
        try:
            session.execute(stmt)
            out[label] = "ALLOWED"
        except DatasetNotAllowed as e:
            out[label] = "refused" if "PIT revision-time risk" in str(e) else f"refused-without-the-reason: {e}"
    try:
        session.execute(select(DailyPrice).where(DailyPrice.security_id == 1), {"x": AuditRecord(total_net=1)})
        out["audit_result"] = "ALLOWED"
    except DatasetNotAllowed:
        out["audit_result"] = "refused"
    return out


def _assert_closed(got: dict) -> None:
    assert got["type"] == "ResearchSession" and got["purpose"] is Purpose.RESEARCH
    for k, v in got.items():
        if k not in ("type", "purpose"):
            assert v == "refused", (k, v)


# ------------------------------------------------------------------ factor-study
def test_factor_study_cli_hands_research_code_a_research_session_that_refuses_everything_it_should(small, spy_research_engine, monkeypatch):
    seen = {}

    def probing_study_dates(session, *a, **k):  # runs inside the @guarded run_study, with whatever handle the CLI built
        seen["run_study"] = _probe(session)
        raise _Stop()
    monkeypatch.setattr(factors, "study_dates", probing_study_dates)
    real_ready = research_engine_module.check_readiness

    def ready_spy(session, *a, **k):
        seen["check_readiness"] = type(session).__name__
        return real_ready(session, *a, **k)
    monkeypatch.setattr(research_engine_module, "check_readiness", ready_spy)
    with pytest.raises(_Stop):
        cli.main(["factor-study", "--start", str(small.dates[0]), "--end", str(small.dates[3]), "--horizon", "1", "--markets", "TWSE"])
    _assert_closed(seen["run_study"])
    assert seen["check_readiness"] == "ResearchSession"
    assert spy_research_engine == [1]  # the research login, not the application engine


def test_factor_study_cli_saves_through_a_research_session_too(engine, fetcher, synthetic_market, spy_research_engine, monkeypatch, capsys):
    m = synthetic_market
    pipeline.backfill(engine, m.dates[0], m.dates[-1], fetcher)
    set_state(engine, "data_readiness", READY)
    types = {}
    real_save = factors.save_studies

    def save_spy(session, *a, **k):
        types["save_studies"] = type(session).__name__
        return real_save(session, *a, **k)
    monkeypatch.setattr(factors, "save_studies", save_spy)
    cli.main(["factor-study", "--start", str(m.dates[61]), "--end", str(m.dates[-1]), "--horizon", "5", "--markets", "TWSE",
              "--group", "cli_entry_test"])
    out = json.loads(capsys.readouterr().out)
    assert types == {"save_studies": "ResearchSession"} and out["study_ids"]
    assert spy_research_engine == [1]


# ------------------------------------------------------------------ research-registry
def test_research_registry_cli_hands_research_code_a_research_session_that_refuses_everything_it_should(small, spy_research_engine, monkeypatch, capsys):
    seen = {}
    real = registry.registry_listing

    def probing_listing(session):
        seen["registry_listing"] = _probe(session)
        return real(session)  # and it still does its job with that handle
    monkeypatch.setattr(registry, "registry_listing", probing_listing)
    cli.main(["research-registry"])
    _assert_closed(seen["registry_listing"])
    assert json.loads(capsys.readouterr().out) == []
    assert spy_research_engine == [1]


# ------------------------------------------------------------------ reconcile-job (audit service)
def _stuck(engine, fetcher, market, monkeypatch):
    monkeypatch.setattr(reconcile, "STALE_AFTER", timedelta(0))

    class Killed(BaseException):
        pass

    def die(*a, **k):
        raise Killed()
    with monkeypatch.context() as m:
        m.setattr(pipeline, "compute_for_dates", die)
        with pytest.raises(Killed):
            pipeline.run_daily_update(engine, market.dates[3], fetcher)
    with engine.connect() as c:
        return c.execute(text("SELECT id FROM job_runs WHERE status='RUNNING'")).scalar()


@pytest.fixture()
def no_research_engine(monkeypatch):
    def boom():
        raise AssertionError("reconcile-job must not open a research engine")
    monkeypatch.setattr(aqt_db, "research_engine", boom)


def test_reconcile_job_cli_read_path_runs_outside_research_with_the_application_engine_and_is_refused_inside(
        engine, fetcher, small, monkeypatch, capsys, no_research_engine):
    job = _stuck(engine, fetcher, small, monkeypatch)
    handed = []
    real = reconcile.verify_daily_job
    monkeypatch.setattr(reconcile, "verify_daily_job", lambda eng, *a, **k: (handed.append(eng), real(eng, *a, **k))[1])
    cli.main(["reconcile-job", "--job-id", str(job)])
    out = json.loads(capsys.readouterr().out)
    assert out["outcome"] == "DATA_COMPLETE" and set(out) == {"job_run_id", "data_date", "rows_compared", "rows_matching",
                                                             "rows_sha256", "written_scope", "checks", "outcome"}
    assert len(handed) == 1 and isinstance(handed[0], Engine)  # an Engine, never a ResearchSession or a Session
    with research_guard(), pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
        cli.main(["reconcile-job", "--job-id", str(job)])


def test_reconcile_job_cli_record_path_is_an_audit_entry_that_returns_a_summary_only(
        engine, fetcher, small, monkeypatch, capsys, no_research_engine):
    job = _stuck(engine, fetcher, small, monkeypatch)
    handed = []
    real = reconcile.record
    monkeypatch.setattr(reconcile, "record", lambda eng, *a, **k: (handed.append(eng), real(eng, *a, **k))[1])
    with research_guard(), pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
        cli.main(["reconcile-job", "--job-id", str(job), "--record", "--reason", "cli entry test", "--by", "tester"])
    # the command is refused inside research already at the schema check (raw SQL); the audit service itself refuses too:
    with research_guard(), pytest.raises(DatasetNotAllowed, match="AUDIT_ONLY data cannot enter research"):
        reconcile.record(engine, job, "cli entry test", "tester")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM job_reconciliations")).scalar() == 0  # refused before anything was written
    cli.main(["reconcile-job", "--job-id", str(job), "--record", "--reason", "cli entry test", "--by", "tester"])
    out = json.loads(capsys.readouterr().out)
    assert set(out) == {"id", "outcome", "evidence_sha256"} and out["outcome"] == "DATA_COMPLETE"
    assert_summary(out)  # numbers and strings, no rows, no frames, no query handles
    assert len(handed) == 2 and all(isinstance(h, Engine) for h in handed)  # the refused CLI call never reached it; direct + CLI did


def test_the_audit_evidence_object_is_marked_and_refused_by_the_research_entries(engine, fetcher, small, monkeypatch):
    job = _stuck(engine, fetcher, small, monkeypatch)
    evidence = reconcile.verify_daily_job(engine, job)
    assert isinstance(evidence, AuditRecord)
    cfg = factors.StudyConfig(small.dates[0], small.dates[3])
    with session_scope(engine) as s:
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            factors.run_study(s, cfg, evidence)
        with pytest.raises(DatasetNotAllowed, match="PIT revision-time risk"):
            cap.as_research_session(s).execute(select(DailyPrice.security_id), {"x": evidence})


def test_research_code_cannot_import_the_command_line_or_the_audit_modules():
    import ast
    import os
    pkg = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "aqt", "research")
    for f in os.listdir(pkg):
        if f.endswith(".py"):
            tree = ast.parse(open(os.path.join(pkg, f), encoding="utf-8").read())
            for n in ast.walk(tree):
                mods = [n.module] if isinstance(n, ast.ImportFrom) and n.module else [a.name for a in n.names] if isinstance(n, ast.Import) else []
                for m in mods:
                    assert m != "aqt.cli" and not m.startswith("aqt.data.reconcile") and m != "aqt.table_audit", (f, m)


# ------------------------------------------------------------------ the protection label and the production-safe mode (round 7)
def _with_settings(monkeypatch, **kw):
    from aqt.config import Settings
    monkeypatch.setattr(aqt_db, "get_settings", lambda: Settings(**kw))


def test_research_registry_cli_labels_the_protection_on_stderr_and_keeps_stdout_a_plain_list(small, monkeypatch, capsys):
    _with_settings(monkeypatch, research_database_url=None)
    cli.main(["research-registry"])
    cap = capsys.readouterr()
    assert json.loads(cap.out) == []
    assert "RESEARCH PROTECTION: application_layer_only; C3 (database role) NOT established" in cap.err


def test_factor_study_cli_labels_the_protection_on_stderr(small, monkeypatch, capsys):
    _with_settings(monkeypatch, research_database_url=None)
    monkeypatch.setattr(factors, "study_dates", lambda *a, **k: (_ for _ in ()).throw(_Stop()))
    with pytest.raises(_Stop):
        cli.main(["factor-study", "--start", str(small.dates[0]), "--end", str(small.dates[3]), "--horizon", "1", "--markets", "TWSE"])
    assert "RESEARCH PROTECTION: application_layer_only; C3 (database role) NOT established" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["factor-study", "--start", "2026-01-02", "--end", "2026-01-30"], ["research-registry"]])
def test_the_pr8_research_commands_refuse_in_the_production_safe_mode_without_a_research_login(small, monkeypatch, capsys, argv):
    _with_settings(monkeypatch, research_database_url=None, research_require_login=True)
    with pytest.raises(SystemExit) as e:
        cli.main(argv)
    assert "refusing to run research on the application login" in str(e.value)
    assert capsys.readouterr().out == ""  # nothing was run
