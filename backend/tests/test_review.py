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


# ------------------------------------------------------------------ 6-3 version cycle and overfitting checks
def test_deflated_sharpe_penalises_many_trials_and_neighbours_move_one_step():
    import random
    from aqt.review.evolve import deflated_sharpe, neighbours
    rnd = random.Random(7)
    rets = [0.001 + rnd.gauss(0, 0.01) for _ in range(500)]
    one = deflated_sharpe(rets, [0.1])["dsr"]
    many = deflated_sharpe(rets, [rnd.gauss(0, 0.05) for _ in range(50)])["dsr"]
    assert 0 <= many < one <= 1                                                 # more trials -> less credible
    assert deflated_sharpe([0.0, 0.0, 0.0], [0.1])["dsr"] is None
    nb = neighbours({"top_n": 5, "lookback": 10}, {"top_n": [3, 5, 10], "lookback": [5, 10, 20]})
    assert {"top_n": 3, "lookback": 10} in nb and {"top_n": 5, "lookback": 20} in nb and len(nb) == 4


def _proposal(engine, pattern="NO_EDGE"):
    from aqt.models import ResearchProposal
    with session_scope(engine) as s:
        p = ResearchProposal(weakness=f"[{pattern}] SYNTHETIC weakness", hypothesis="SYNTHETIC hypothesis",
                             plan="SYNTHETIC plan")
        s.add(p)
        s.flush()
        return p.id


def _plan(m):
    from aqt.research.registry import EvaluationPlan
    # starts once 60 days of history exist (the strategies' look-back), like the other research tests
    return EvaluationPlan(start=str(m.dates[55]), end=str(m.dates[-1]), train_days=12, test_days=6)


@pytest.fixture()
def research_ready(engine):
    from aqt.jobs.runtime import set_state
    set_state(engine, "data_readiness", {"technical_backtest_ready": True, "fundamental_backtest_ready": False,
                                         "coverage_complete": True, "quality_status": "REVIEWED_WITH_EXCLUSIONS",
                                         "window": "2019-01-01..2099-12-31"})


def test_cycle_stops_at_the_first_failed_gate_and_logs_it(engine, market, research_ready):
    """Real gates (100 trades, 3 years ...): a short SYNTHETIC history fails the in-sample gate, so nothing is
    promoted, the proposal is REJECTED and every failure is in the stage log."""
    from aqt.models import ResearchProposal, StrategyStageChange, StrategyVersion
    from aqt.review import evolve
    pid = _proposal(engine)
    with session_scope(engine) as s:
        out = evolve.evolve_proposal(s, pid, "ma_trend_momentum", {"top_n": 5, "lookback": 10, "rebalance": "week"},
                                     _plan(market))
        assert out["status"] == "REJECTED" and len(out["results"]) == 3
        for r in out["results"]:
            assert r["BACKTESTED"]["passed"] is False and "OOS_REVIEWED" not in r
            v = s.get(StrategyVersion, r["strategy_version_id"])
            assert v.stage == "CANDIDATE"
            log = s.scalars(select(StrategyStageChange.reason).where(
                StrategyStageChange.strategy_version_id == v.id).order_by(StrategyStageChange.id)).all()
            assert log[0] == "registered before evaluation" and log[-1].startswith("gate NOT met")
        assert "沒有版本通過" in s.get(ResearchProposal, pid).conclusion
        kids = s.scalars(select(ResearchProposal).where(ResearchProposal.candidate_version_id.is_not(None))).all()
        assert len(kids) == 3 and all(k.status == "REJECTED" and "停在回測關" in k.conclusion for k in kids)


def test_cycle_can_promote_through_every_gate_when_the_rules_allow(engine, market, research_ready, monkeypatch):
    from aqt.models import ResearchProposal, StrategyStageChange, StrategyVersion
    from aqt.research import promotion as pr
    from aqt.review import evolve
    for stage in pr.RULES:   # SYNTHETIC history is short: loosen size rules only, to exercise the whole path
        monkeypatch.setitem(pr.RULES[stage], "min_trades", 1)
        monkeypatch.setitem(pr.RULES[stage], "min_years", 0.0)
        monkeypatch.setitem(pr.RULES[stage], "min_sharpe", -99.0)
        monkeypatch.setitem(pr.RULES[stage], "min_excess_return", None)   # SYNTHETIC index too short for it
    monkeypatch.setitem(pr.RULES["WF_REVIEWED"], "min_windows", 1)
    monkeypatch.setitem(pr.RULES["WF_REVIEWED"], "min_positive_window_share", 0.0)
    monkeypatch.setitem(evolve.OVERFIT, "min_dsr", 0.0)
    monkeypatch.setitem(evolve.OVERFIT, "min_stable_share", 0.0)
    pid = _proposal(engine)
    with session_scope(engine) as s:
        out = evolve.evolve_proposal(s, pid, "ma_trend_momentum", {"top_n": 5, "lookback": 10, "rebalance": "week"},
                                     _plan(market))
        assert out["status"] == "ACCEPTED" and out["dsr_trials"] == 3
        r = out["results"][0]
        assert r["BACKTESTED"]["passed"] and r["OOS_REVIEWED"]["passed"] and r["WF_REVIEWED"]["passed"]
        assert r["overfitting"]["deflated_sharpe"]["trials"] == 3 and r["overfitting"]["neighbours"]
        v = s.get(StrategyVersion, r["strategy_version_id"])
        assert v.stage == "WF_REVIEWED"
        reasons = s.scalars(select(StrategyStageChange.reason).where(
            StrategyStageChange.strategy_version_id == v.id).order_by(StrategyStageChange.id)).all()
        assert "overfitting check met" in reasons
        p = s.get(ResearchProposal, pid)
        assert p.candidate_version_id is None and f"id {v.id}" in p.conclusion and "操作者指定" in p.conclusion
        child = s.scalar(select(ResearchProposal).where(ResearchProposal.candidate_version_id == v.id))
        assert child.status == "ACCEPTED" and "通過全部關卡" in child.conclusion
    from fastapi.testclient import TestClient
    from aqt.api.main import app, db

    def _db():
        with session_scope(engine) as s2:
            yield s2
    app.dependency_overrides[db] = _db
    try:
        body = TestClient(app).get("/api/research").json()
    finally:
        app.dependency_overrides.clear()
    top = [x for x in body["proposals"] if x["id"] == pid]
    assert len(top) == 1 and len(body["proposals"]) == 1                     # version rows nest under their origin
    vs = top[0]["versions"]
    assert len(vs) == 3 and any(v["stage"] == "WF_REVIEWED" for v in vs)
    gates = [g for v in vs for g in v["gates"]]
    assert gates[0]["reason"] == "registered before evaluation"
    assert any("overfitting" in g and g["overfitting"]["trials"] == 3 for g in gates)


def test_risk_rule_proposals_are_left_open_with_the_reason(engine, market, research_ready):
    from aqt.models import ResearchProposal
    from aqt.review import evolve
    pid = _proposal(engine, "REGIME_LOSS")   # no review facts -> which regime is unknown
    with session_scope(engine) as s:
        out = evolve.evolve_proposal(s, pid, "ma_trend_momentum", {"top_n": 5, "lookback": 10, "rebalance": "week"},
                                     _plan(market))
        p = s.get(ResearchProposal, pid)
        assert out["skipped"] and p.status == "OPEN" and "市場環境" in p.conclusion


def test_risk_proposals_become_stop_and_trailing_variants_of_the_account_rules():
    from aqt.review.evolve import variants_for
    base = {"top_n": 5, "stop_loss_pct": 0.07}
    assert [v["stop_loss_pct"] for v in variants_for("STOP_WHIPSAW", base)] == [0.10, 0.14, 0.20]
    assert all(v["top_n"] == 5 for v in variants_for("STOP_WHIPSAW", base))      # only the rule under test moves
    assert [v["trailing_stop_pct"] for v in variants_for("GAVE_BACK", base)] == [0.05, 0.08, 0.12]
    assert variants_for("REGIME_LOSS", base, {"regime": "BEAR_HIGH_VOL"}) == [{**base, "avoid_regimes": ["BEAR_HIGH_VOL"]}]
    assert variants_for("REGIME_LOSS", base, {"regime": "UNKNOWN"}) == []
    assert [v["min_score"] for v in variants_for("EARLY_ADVERSE", {"top_n": 10, "min_score": 0.0})] == [50.0, 60.0, 70.0]


def test_scheduled_evolve_tests_a_stop_proposal_with_the_account_rules(engine, market, traded, research_ready):
    from aqt.models import ResearchProposal, StrategyVersion
    from aqt.review import period as rp
    from aqt.review.evolve import evolve_pending, pattern_of
    m = market
    with session_scope(engine) as s:
        rp.review_period(s, traded, "MONTHLY", m.dates[61], m.dates[-1])
        out = evolve_pending(s, m.dates[-1], years=1, limit=1)
        tested = [r for r in out if not r.get("skipped")]
        assert len(tested) == 1                                                 # STOP_WHIPSAW from the SYNTHETIC run
        p = s.get(ResearchProposal, tested[0]["proposal_id"])
        assert pattern_of(p) == "STOP_WHIPSAW" and p.status in ("ACCEPTED", "REJECTED") and p.conclusion
        versions = s.scalars(select(StrategyVersion)).all()
        assert sorted(v.params["stop_loss_pct"] for v in versions) == [0.05, 0.07, 0.10]   # wider than its 2% stop
        for r in out:
            if r.get("skipped"):
                q = s.get(ResearchProposal, r["proposal_id"])
                assert q.status == "OPEN" and q.conclusion.startswith("尚未檢驗")


def test_full_learning_loop_end_to_end(engine, market, traded, research_ready, monkeypatch):
    """6-4: simulated trading -> daily review -> period review -> proposal -> new versions -> every gate ->
    decision, with every step on an append-only record and the account itself never changed."""
    from aqt.models import (Review, ResearchProposal, SimAccount, StrategyStageChange, StrategyVersion,
                            SystemState)
    from aqt.review import daily as rd, evolve, period as rp
    m = market
    with session_scope(engine) as s:
        before_plan = dict(s.get(SystemState, f"sim_account:{traded}").value)
        rd.review_day(s, traded, m.dates[-1])
        out = rp.review_period(s, traded, "MONTHLY", m.dates[61], m.dates[-1])
        assert out["proposals"]
        # a NO_EDGE weakness of the same account (the SYNTHETIC run does not raise one; add it the way a
        # review would, pointing at the review), so the backtestable branch of the loop runs too
        rev_id = out["review_id"]
        p = ResearchProposal(weakness="[NO_EDGE] SYNTHETIC: average trade below costs",
                             hypothesis="SYNTHETIC: fewer holdings concentrate on stronger signals",
                             plan="SYNTHETIC: test top_n variants", origin_review_id=rev_id)
        s.add(p)
        s.flush()
        res = evolve.evolve_pending(s, m.dates[-1], years=1, limit=5)
        tested = [r for r in res if not r.get("skipped")]
        mine = [r for r in tested if r["proposal_id"] == p.id]
        assert len(mine) == 1 and mine[0]["status"] in ("ACCEPTED", "REJECTED") and p.conclusion
        versions = s.scalars(select(StrategyVersion)).all()
        assert len(versions) == sum(len(r["results"]) for r in tested) >= 1
        for v in versions:                                                      # every version has a full trail
            assert s.scalars(select(StrategyStageChange).where(
                StrategyStageChange.strategy_version_id == v.id)).first() is not None
            assert v.stage in ("CANDIDATE", "BACKTESTED", "OOS_REVIEWED", "WF_REVIEWED")
        kinds = {r.period_type for r in s.scalars(select(Review)).all()}
        assert {"DAILY", "MONTHLY"} <= kinds
        assert s.get(SystemState, f"sim_account:{traded}").value == before_plan   # research never edits accounts
        assert s.get(SimAccount, traded).mode == "SIMULATION"
