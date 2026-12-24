"""What protects a research command when AQT_RESEARCH_DATABASE_URL is missing, stated the same way everywhere.

  * default (development): fall back to the application login, loudly, and ALWAYS labelled "application layer only, C3 not
    established" (log, stderr, JSON output)
  * AQT_RESEARCH_REQUIRE_LOGIN=true (production-safe): refuse to run instead of falling back
  * a configured research login is still labelled "C3 not established": this process cannot see what that login may read, and the
    role and the database-side interface are proposals

Nothing here connects to a database role or changes any environment; settings are replaced inside the test process only.
"""
import json
import logging
import os

import pytest

from aqt import cli, db
from aqt.config import Settings

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "postgresql+psycopg://aqt_research:x@h:5432/aqt"


def _settings(monkeypatch, **kw):
    monkeypatch.setattr(db, "get_settings", lambda: Settings(**kw))


def test_the_default_without_a_research_login_is_a_loud_application_layer_only_fallback(monkeypatch, caplog):
    _settings(monkeypatch, research_database_url=None)
    logger = logging.getLogger("aqt")
    logger.addHandler(caplog.handler)
    try:
        db.research_engine()
    finally:
        logger.removeHandler(caplog.handler)
    assert "application-level only" in caplog.text and "C3 NOT established" in caplog.text
    p = db.research_protection()
    assert p["mode"] == "application_layer_only" and p["c3_established"] is False and p["fail_closed_when_login_missing"] is False
    assert "application layer only" in p["note"] and "C3 NOT established" in p["note"]


def test_the_production_safe_mode_refuses_instead_of_falling_back(monkeypatch):
    _settings(monkeypatch, research_database_url=None, research_require_login=True)
    with pytest.raises(db.ResearchLoginRequired, match="refusing to run research on the application login"):
        db.research_engine()
    assert db.research_protection()["fail_closed_when_login_missing"] is True and db.research_protection()["c3_established"] is False


def test_the_production_safe_mode_with_a_login_configured_uses_it_and_still_does_not_claim_c3(monkeypatch):
    _settings(monkeypatch, research_database_url=URL, research_require_login=True)
    assert db.research_engine().url.username == "aqt_research"
    p = db.research_protection()
    assert p["mode"] == "separate_login_configured" and p["c3_established"] is False
    assert "NOT established" in p["note"] and "cannot verify" in p["note"]


@pytest.mark.parametrize("kw", [dict(), dict(research_database_url=URL), dict(research_require_login=True),
                                dict(research_database_url=URL, research_require_login=True)])
def test_c3_is_never_reported_as_established_in_any_mode(monkeypatch, kw):
    _settings(monkeypatch, **kw)
    assert db.research_protection()["c3_established"] is False


class _Result:
    metrics = {"sharpe": 0.0}
    rejections = []

    def results_hash(self):
        return "h" * 8


def _no_schema_check(monkeypatch):
    """On the integration (PR #7) main() first checks the schema on the application engine; this test has no database."""
    try:
        from aqt import schema_guard
    except ImportError:  # the PIT branch has no schema guard
        return
    monkeypatch.setattr(schema_guard, "require_schema", lambda engine: None)


def _fake_backtest(monkeypatch):
    _no_schema_check(monkeypatch)
    from aqt.research import evaluation
    monkeypatch.setattr(evaluation, "run_and_save", lambda *a, **k: (1, _Result()))
    # the CLI opens a session on whatever engine research_engine() returned; a stand-in keeps this test off any database
    from contextlib import contextmanager

    @contextmanager
    def fake_scope(engine=None):
        yield object()
    monkeypatch.setattr(cli, "session_scope", fake_scope, raising=False)
    import aqt.db as aqt_db
    monkeypatch.setattr(aqt_db, "session_scope", fake_scope)


def test_a_research_command_prints_the_protection_on_stderr_and_in_its_json(monkeypatch, capsys):
    _settings(monkeypatch, research_database_url=None)
    monkeypatch.setattr(db, "get_engine", lambda url=None: object())
    _fake_backtest(monkeypatch)
    cli.main(["backtest", "--strategy", "ma_trend_momentum", "--start", "2026-01-02", "--end", "2026-01-30"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert out["protection"]["mode"] == "application_layer_only" and out["protection"]["c3_established"] is False
    assert "RESEARCH PROTECTION: application_layer_only; C3 (database role) NOT established" in cap.err


def test_a_research_command_refuses_to_run_in_the_production_safe_mode_without_a_login(monkeypatch, capsys):
    _settings(monkeypatch, research_database_url=None, research_require_login=True)
    monkeypatch.setattr(db, "get_engine", lambda url=None: object())  # main() builds the application engine lazily; it is never used
    _fake_backtest(monkeypatch)
    with pytest.raises(SystemExit) as e:
        cli.main(["backtest", "--strategy", "ma_trend_momentum", "--start", "2026-01-02", "--end", "2026-01-30"])
    assert "refusing to run research on the application login" in str(e.value)
    assert capsys.readouterr().out == ""  # nothing was run, nothing was printed to stdout


def test_the_settings_document_the_mode_and_the_default_label():
    """(The repository root .env.example documents the same; it is outside the test image, so the review verifier checks it.)"""
    text = open(os.path.join(BACKEND, "aqt", "config.py"), encoding="utf-8").read()
    assert "research_require_login" in text and "research_database_url" in text
    assert "application layer only" in text and "C3 NOT established" in text
