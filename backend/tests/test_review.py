"""PHASE 6: reviews and strategy evolution. SYNTHETIC market; the API is never called (fake client or none)."""
from datetime import datetime, time
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from aqt.ai import summary
from aqt.data import pipeline
from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.models import ClosedTrade, LlmCall, Review
from aqt.review import daily as rd
from aqt.sim import daily, ledger
from aqt.sim.settings import resolve

PLAN = daily.AccountPlan("MECHANISM_TEST", "ma_trend_momentum", {"top_n": 3, "lookback": 10, "rebalance": "week"})


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    pipeline.backfill(engine, synthetic_market.dates[0], synthetic_market.dates[-1], fetcher)
    return synthetic_market


@pytest.fixture()
def traded(engine, market, monkeypatch):
    """An account with tight stops and targets so that trades close, winners and losers both."""
    monkeypatch.setattr(summary.get_settings(), "anthropic_api_key", None)
    m = market
    with session_scope(engine) as s:
        aid = ledger.open_account(s, "SYNTHETIC review", D(3_000_000),
                                  resolve("BALANCED", position_size_pct="0.30", stop_loss_pct="0.02",
                                          take_profit_pct="0.03"),
                                  datetime.combine(m.dates[60], time(9), tzinfo=TPE))
        daily.set_plan(s, aid, PLAN)
    for d in m.dates[61:]:
        with session_scope(engine) as s:
            daily.run_day(s, aid, d)
    return aid


def _exit_days(engine, aid):
    with session_scope(engine) as s:
        return sorted({t.exit_time.astimezone(TPE).date() for t in
                       s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == aid))})


def test_daily_review_explains_every_trade_closed_that_day(engine, market, traded):
    days = _exit_days(engine, traded)
    assert days, "the SYNTHETIC run must close trades"
    d = days[0]
    with session_scope(engine) as s:
        out = rd.review_day(s, traded, d)
        r = s.get(Review, out["review_id"])
        n = s.scalar(select(ClosedTrade.id).where(ClosedTrade.account_id == traded).limit(1))
        closed_that_day = [t for t in s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == traded))
                           if t.exit_time.astimezone(TPE).date() == d]
    assert n and out["created"] and out["closed_trades"] == len(closed_that_day)
    f = r.findings
    assert {x["closed_trade_id"] for x in f["trades"]} == {t.id for t in closed_that_day}   # none left out
    for x in f["trades"]:
        assert ("WIN" in x["tags"]) == (x["net_pnl"] > 0) and x["expected"]["reasoning"]
        assert x["entry_price"] and x["actual"]["max_adverse"] is not None
        if "STOPPED" in x["tags"]:
            assert x["exit_reason"] == "STOP"
    assert "模擬" in r.content_md and f["source"] == "FALLBACK"
    with session_scope(engine) as s:
        assert rd.review_day(s, traded, d)["created"] is False                   # once per account per day


def test_daily_review_uses_only_data_known_on_the_day(engine, market, traded):
    from aqt.models import DailyPrice
    from sqlalchemy import update
    d = _exit_days(engine, traded)[0]
    with session_scope(engine) as s:
        before = [rd.analyse_trade(s, t, d) for t in s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == traded))
                  if t.exit_time.astimezone(TPE).date() == d]
        s.execute(update(DailyPrice).where(DailyPrice.trade_date > d).values(high=DailyPrice.high * 3, low=DailyPrice.low / 3))
        s.flush()
        after = [rd.analyse_trade(s, t, d) for t in s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == traded))
                 if t.exit_time.astimezone(TPE).date() == d]
        s.rollback()
    assert before == after


def test_daily_review_narration_is_budgeted_and_recorded(engine, market, traded, monkeypatch):
    monkeypatch.setattr(summary.get_settings(), "anthropic_api_key", "sk-test")
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="今天停損兩筆。")], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=1500, output_tokens=200))
    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    d = _exit_days(engine, traded)[0]
    with session_scope(engine) as s:
        out = rd.review_day(s, traded, d, client=fake)
        r = s.get(Review, out["review_id"])
        call = s.get(LlmCall, r.llm_call_id)
    assert out["source"] == "CLAUDE" and call.purpose == rd.KIND and "今天停損兩筆" in r.content_md
    assert "net_pnl" in calls[0]["messages"][0]["content"] and calls[0]["system"] == rd.SYSTEM
    assert "淨損益" in r.content_md                                              # the code-built facts stay in


# ------------------------------------------------------------------ 6-2 weekly / monthly reviews and proposals
def test_period_review_counts_every_trade_and_raises_proposals_once(engine, market, traded):
    from aqt.models import ResearchProposal
    from aqt.review import period as rp
    m = market
    start, end = m.dates[61], m.dates[-1]
    with session_scope(engine) as s:
        out = rp.review_period(s, traded, "MONTHLY", start, end)
        r = s.get(Review, out["review_id"])
        n_closed = len([t for t in s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == traded))])
        props = s.scalars(select(ResearchProposal).where(ResearchProposal.origin_review_id == r.id)).all()
    st = r.findings["stats"]
    assert st["closed_trades"] == n_closed == st["wins"] + st["losses"]          # losers counted too
    assert len(r.findings["trade_ids"]) == n_closed
    assert [p.id for p in props] == out["proposals"]
    for p in props:                                                              # every proposal: weakness + method
        assert p.weakness.startswith("[") and p.plan and p.hypothesis and p.status == "OPEN"
    raised = {p["pattern"] for p in r.findings["proposals"]}
    assert raised, "the SYNTHETIC losing run must raise at least one proposal"
    for key in raised:
        min_n = rp.RULES[key][0]
        f = next(x["facts"] for x in r.findings["proposals"] if x["pattern"] == key)
        assert f["n"] >= min_n                                                   # never from a tiny sample
    with session_scope(engine) as s:
        again = rp.review_period(s, traded, "WEEKLY", start, end)                # same patterns, another review
        assert again["proposals"] == []                                          # an OPEN one already exists


def test_proposal_thresholds_and_minimum_samples(engine, market, traded, monkeypatch):
    from aqt.review import period as rp
    m = market
    monkeypatch.setitem(rp.RULES, "EARLY_ADVERSE", (1, 0.0) + rp.RULES["EARLY_ADVERSE"][2:])
    monkeypatch.setitem(rp.RULES, "NO_EDGE", (10_000,) + rp.RULES["NO_EDGE"][1:])
    with session_scope(engine) as s:
        out = rp.review_period(s, traded, "WEEKLY", m.dates[61], m.dates[-1])
        pats = {p["pattern"] for p in s.get(Review, out["review_id"]).findings["proposals"]}
    assert "EARLY_ADVERSE" in pats and "NO_EDGE" not in pats


def test_period_ends_on_the_last_trading_day_of_a_week_and_month(engine, market):
    from datetime import date
    from aqt.review.period import period_ends
    m = market
    with session_scope(engine) as s:
        fridays = [d for d in m.dates if d.weekday() == 4]
        assert any(p == "WEEKLY" for p, _, _ in period_ends(s, fridays[0]))
        assert period_ends(s, [d for d in m.dates if d.weekday() == 1][0]) == [] or \
            all(p == "MONTHLY" for p, _, _ in period_ends(s, [d for d in m.dates if d.weekday() == 1][0]))
        last_jan = max(d for d in m.dates if d.month == 1)
        assert ("MONTHLY", date(2024, 1, 1), date(2024, 1, 31)) in period_ends(s, last_jan)
