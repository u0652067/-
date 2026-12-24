"""PHASE 5-1: endpoints the website needs. Writes need the token; everything stays SIMULATION."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from aqt.api.main import app, db
from aqt.config import get_settings
from aqt.db import session_scope
from aqt.models import AccountSettingsHistory, SimAccount, SystemState

TOKEN = "SYNTHETIC-test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(engine, monkeypatch):
    def _db():
        with session_scope(engine) as s:
            yield s
    app.dependency_overrides[db] = _db
    monkeypatch.setattr(get_settings(), "api_write_token", TOKEN)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_writes_are_refused_without_a_configured_token_or_with_a_wrong_one(client, monkeypatch):
    body = {"name": "x", "capital": "1000000"}
    assert client.post("/api/sim/accounts", json=body).status_code == 401
    assert client.post("/api/sim/accounts", json=body, headers={"Authorization": "Bearer nope"}).status_code == 401
    monkeypatch.setattr(get_settings(), "api_write_token", None)
    assert client.post("/api/sim/accounts", json=body, headers=H).status_code == 403


def test_open_change_settings_pause_and_resume_a_simulated_account(client, engine):
    r = client.post("/api/sim/accounts", headers=H,
                    json={"name": "網站帳戶", "capital": "1000000", "risk_level": "CONSERVATIVE"})
    assert r.status_code == 201 and r.json()["mode"] == "SIMULATION"
    aid = r.json()["account_id"]
    with session_scope(engine) as s:
        assert s.get(SimAccount, aid).mode == "SIMULATION"
        plan = s.get(SystemState, f"sim_account:{aid}").value
        assert plan["purpose"] == "OFFICIAL" and plan["strategy_version_id"] is None   # waits for a promoted version
    st = client.get(f"/api/sim/accounts/{aid}/settings").json()
    assert st["current"]["risk_level"] == "CONSERVATIVE" and st["current"]["max_positions"] == 5
    r = client.put(f"/api/sim/accounts/{aid}/settings", headers=H,
                   json={"risk_level": "BALANCED", "max_positions": 3, "stop_loss_pct": "0.05"})
    assert r.status_code == 200 and r.json()["current"]["max_positions"] == 3
    assert float(r.json()["current"]["stop_loss_pct"]) == 0.05
    with session_scope(engine) as s:
        hist = s.scalars(select(AccountSettingsHistory).where(AccountSettingsHistory.account_id == aid)).all()
        assert [h.changed_by for h in hist] == ["user", "web"]                         # history kept, never rewritten
    assert len(client.get(f"/api/sim/accounts/{aid}/settings").json()["history"]) == 2
    assert client.post(f"/api/sim/accounts/{aid}/pause", headers=H).json()["status"] == "STOPPED"
    assert client.post(f"/api/sim/accounts/{aid}/resume", headers=H).json()["status"] == "RUNNING"


@pytest.mark.parametrize("bad", [{"capital": "-5"}, {"capital": "abc"}, {"capital": "1000", "stop_loss_pct": "2"},
                                 {"capital": "1000", "risk_level": "YOLO"}, {"capital": "1000", "mode": "REAL"}])
def test_invalid_values_are_refused(client, bad):
    r = client.post("/api/sim/accounts", headers=H, json={"name": "x", **bad})
    if "mode" in bad:   # unknown fields are ignored: there is no mode to choose, it is always SIMULATION
        assert r.status_code == 201 and r.json()["mode"] == "SIMULATION"
    else:
        assert r.status_code == 422


def test_empty_database_gives_empty_lists_not_made_up_numbers(client):
    d = client.get("/api/dashboard").json()
    assert d["accounts"] == [] and d["market_regime"] is None and d["empty_text"] == "尚無資料"
    assert "SIMULATION" in d["note"]
    assert client.get("/api/strategies").json()["data"] == []
    r = client.get("/api/research").json()
    assert r["reviews"] == [] and r["proposals"] == [] and r["factor_studies"] == []
    assert client.get("/api/sim/accounts/999/settings").status_code == 404
