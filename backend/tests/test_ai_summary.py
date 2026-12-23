"""PHASE 4-4: Claude daily decision summary. The API is never called in tests: a fake client stands in."""
from datetime import date, datetime, time
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from aqt.ai import summary
from aqt.data.pit import DECISION_TIME, TPE, at_tpe
from aqt.db import session_scope
from aqt.models import LlmCall, Review, TradeDecision
from aqt.sim import ledger
from aqt.sim.settings import resolve

DAY = date(2026, 3, 2)


class FakeClient:
    def __init__(self, text="今天模擬買進一檔。", stop="end_turn", fail=False, tin=900, tout=120):
        self.calls, self.text, self.stop, self.fail, self.tin, self.tout = [], text, stop, fail, tin, tout
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("network down")
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)], stop_reason=self.stop,
                               usage=SimpleNamespace(input_tokens=self.tin, output_tokens=self.tout))


@pytest.fixture
def account(engine):
    with session_scope(engine) as s:
        aid = ledger.open_account(s, "SYNTHETIC summary", D(1_000_000), resolve("BALANCED"),
                                  datetime.combine(DAY, time(9), tzinfo=TPE))
        s.add(TradeDecision(account_id=aid, decided_at=at_tpe(DAY, DECISION_TIME),
                            data_cutoff_at=at_tpe(DAY, DECISION_TIME), action="SKIP", approved=False,
                            reasoning="SYNTHETIC: safe mode on, no new positions", risk_check={}))
    return aid


def _settings(monkeypatch, key="sk-test", budget=1.0):
    st = summary.get_settings()
    monkeypatch.setattr(st, "anthropic_api_key", key)
    monkeypatch.setattr(st, "llm_daily_budget_usd", budget)


def test_claude_summary_is_recorded_with_cost_and_written_once(engine, account, monkeypatch):
    _settings(monkeypatch)
    fake = FakeClient()
    with session_scope(engine) as s:
        out = summary.summarize_day(s, account, DAY, client=fake)
    assert out["source"] == "CLAUDE" and out["created"]
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-6" and "simulation_only" in kw["messages"][0]["content"]
    assert "safe mode" in kw["messages"][0]["content"]                      # the decisions are the only input
    with session_scope(engine) as s:
        call = s.get(LlmCall, out["llm_call_id"])
        assert (call.purpose, call.input_tokens, call.output_tokens, call.status) == (summary.PURPOSE, 900, 120, "OK")
        assert call.cost_usd == pytest.approx((900 * 4 + 120 * 20) / 1e6)
        r = s.get(Review, out["review_id"])
        assert "今天模擬買進一檔" in r.content_md and "模擬" in r.content_md and r.llm_call_id == call.id
        again = summary.summarize_day(s, account, DAY, client=fake)
    assert not again["created"] and len(fake.calls) == 1                     # idempotent: no second call


def test_no_key_budget_and_failure_fall_back_to_code_text(engine, account, monkeypatch):
    _settings(monkeypatch, key=None)
    with session_scope(engine) as s:
        out = summary.summarize_day(s, account, DAY)
        assert out["source"] == "FALLBACK" and "API_KEY" in out["fallback_reason"]
        assert "safe mode" in s.get(Review, out["review_id"]).content_md
        assert s.scalar(select(LlmCall).where(LlmCall.purpose == summary.PURPOSE)) is None


@pytest.mark.parametrize("case", ["budget", "error", "refusal"])
def test_claude_is_skipped_or_replaced_when_it_cannot_be_trusted(engine, account, monkeypatch, case):
    _settings(monkeypatch, budget=0.0001 if case == "budget" else 1.0)
    fake = FakeClient(fail=case == "error", stop="refusal" if case == "refusal" else "end_turn")
    with session_scope(engine) as s:
        out = summary.summarize_day(s, account, DAY, client=fake)
        assert out["source"] == "FALLBACK"
        if case == "budget":
            assert fake.calls == [] and "budget" in out["fallback_reason"]
        else:
            call = s.get(LlmCall, out["llm_call_id"])                         # a failed call is still recorded
            assert call.status == ("ERROR" if case == "error" else "REFUSED")
        assert "今天模擬買進一檔" not in s.get(Review, out["review_id"]).content_md
