"""PHASE 3-1: risk settings and the Risk Manager. Every user setting must change behaviour.
All accounts and prices here are SYNTHETIC."""
from dataclasses import replace
from decimal import Decimal as D

import pytest

from aqt.sim import risk
from aqt.sim.risk import AccountState, MarketContext, OrderRequest
from aqt.sim.settings import PRESETS, RiskSettings, from_row, resolve, save

S = RiskSettings()  # BALANCED defaults
MKT = MarketContext(safe_mode=False, eligible=frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10}))


def acct(equity=1_000_000, cash=None, prev=None, peak=None, holdings=None, values=None, pending=()):
    e = D(equity)
    return AccountState(e, D(cash if cash is not None else equity), D(prev if prev is not None else equity),
                        D(peak if peak is not None else equity), holdings or {}, values or {}, frozenset(pending))


def buy(sid=1, shares=1000, price="50"):
    return OrderRequest("BUY", sid, shares, D(price))


# ------------------------------------------------------------------ settings
def test_presets_differ_and_overrides_win():
    c, b, a = (PRESETS[k] for k in ("CONSERVATIVE", "BALANCED", "AGGRESSIVE"))
    assert c.position_size_pct < b.position_size_pct < a.position_size_pct
    assert c.max_positions < b.max_positions < a.max_positions
    s = resolve("CONSERVATIVE", max_positions=3, stop_loss_pct="0.03")
    assert s.max_positions == 3 and s.stop_loss_pct == D("0.03") and s.position_size_pct == c.position_size_pct


@pytest.mark.parametrize("bad", [dict(position_size_pct=D("0")), dict(max_positions=0), dict(risk_level="YOLO"),
                                 dict(stop_loss_pct=D("1.5")), dict(allow_day_trade=True)])
def test_invalid_settings_are_refused(bad):
    with pytest.raises(ValueError):
        replace(S, **bad)


def test_unknown_setting_is_refused():
    with pytest.raises(ValueError):
        resolve("BALANCED", leverage=3)


# ------------------------------------------------------------------ each setting changes behaviour
def test_position_size_pct_changes_the_size():
    a = acct(1_000_000)
    small, big = replace(S, position_size_pct=D("0.05")), replace(S, position_size_pct=D("0.20"))
    assert risk.size_buy(small, a, 1, D("50")) == 0          # 50,000 budget < one lot of 50,400 incl. reserve
    assert risk.size_buy(big, a, 1, D("50")) == 3000         # 200,000 budget -> 3 lots
    assert risk.size_buy(replace(S, position_size_pct=D("0.20")), a, 1, D("20")) == 9000
    v_small = risk.check_order(small, a, MKT, buy(shares=2000))
    v_big = risk.check_order(big, a, MKT, buy(shares=2000))
    assert not v_small.approved and v_small.rule == "position_size" and v_big.approved


def test_initial_capital_changes_the_size():
    assert risk.size_buy(S, acct(1_000_000), 1, D("50")) == 1000
    assert risk.size_buy(S, acct(10_000_000), 1, D("50")) == 19000


def test_max_positions_refuses_a_new_name_but_not_adding_to_one_held():
    held = {i: 1000 for i in range(1, 4)}
    a = acct(10_000_000, holdings=held, values={i: D(50_000) for i in held})
    three, eight = replace(S, max_positions=3), replace(S, max_positions=8)
    assert risk.check_order(three, a, MKT, buy(sid=9)).rule == "max_positions"
    assert risk.check_order(eight, a, MKT, buy(sid=9)).approved
    assert risk.check_order(three, a, MKT, buy(sid=2)).approved          # adding to a held name is not a new position
    pending = acct(10_000_000, holdings=held, values={i: D(50_000) for i in held}, pending=[7])
    assert risk.check_order(replace(S, max_positions=4), pending, MKT, buy(sid=9)).rule == "max_positions"


def test_max_daily_loss_stops_new_buys_but_not_sells():
    a = acct(970_000, prev=1_000_000, holdings={1: 1000})                 # -3% today
    assert risk.check_order(replace(S, max_daily_loss_pct=D("0.02")), a, MKT, buy(sid=2)).rule == "max_daily_loss"
    assert risk.check_order(replace(S, max_daily_loss_pct=D("0.05")), a, MKT, buy(sid=2)).approved
    assert risk.check_order(replace(S, max_daily_loss_pct=D("0.02")), a, MKT,
                            OrderRequest("SELL", 1, 1000, D("50"))).approved


def test_max_drawdown_stops_new_buys():
    a = acct(880_000, prev=880_000, peak=1_000_000)                       # -12% from the peak
    assert risk.check_order(replace(S, max_drawdown_pct=D("0.10")), a, MKT, buy()).rule == "max_drawdown"
    assert risk.check_order(replace(S, max_drawdown_pct=D("0.15")), a, MKT, buy()).approved


def test_stop_loss_take_profit_and_trailing_change_the_exit():
    cost = D("100")
    assert risk.exit_signal(replace(S, stop_loss_pct=D("0.05")), cost, D("94"), D("100")) == "STOP"
    assert risk.exit_signal(replace(S, stop_loss_pct=D("0.08")), cost, D("94"), D("100")) is None
    assert risk.exit_signal(replace(S, take_profit_pct=D("0.10")), cost, D("111"), D("111")) == "TARGET"
    assert risk.exit_signal(replace(S, take_profit_pct=D("0.20")), cost, D("111"), D("111")) is None
    assert risk.exit_signal(replace(S, take_profit_pct=None), cost, D("150"), D("150")) is None
    trail = replace(S, take_profit_pct=None, trailing_stop_pct=D("0.08"))
    assert risk.exit_signal(trail, cost, D("110"), D("125")) == "TRAIL"   # 12% below the high
    assert risk.exit_signal(replace(trail, trailing_stop_pct=D("0.15")), cost, D("110"), D("125")) is None


def test_risk_level_changes_behaviour_through_its_preset():
    a = acct(1_000_000)
    sizes = {k: risk.size_buy(p, a, 1, D("20")) for k, p in PRESETS.items()}
    assert sizes["CONSERVATIVE"] < sizes["BALANCED"] < sizes["AGGRESSIVE"]
    dd = acct(900_000, prev=900_000, peak=1_000_000)                       # -10%
    verdicts = {k: risk.check_order(p, dd, MKT, buy(price="10")).approved for k, p in PRESETS.items()}
    assert verdicts == {"CONSERVATIVE": False, "BALANCED": True, "AGGRESSIVE": True}


# ------------------------------------------------------------------ other hard rules
def test_safe_mode_refuses_buys_and_allows_sells():
    safe = replace(MKT, safe_mode=True)
    a = acct(holdings={1: 2000})
    assert risk.check_order(S, a, safe, buy(sid=2)).rule == "safe_mode"
    assert risk.check_order(S, a, safe, OrderRequest("SELL", 1, 2000, D("50"))).approved


def test_ineligible_odd_lot_cash_and_short_sell_are_refused():
    a = acct(1_000_000, cash=40_000)
    assert risk.check_order(S, acct(), MKT, buy(sid=99)).rule == "eligible"
    assert risk.check_order(S, acct(), MKT, buy(shares=1500)).rule == "board_lot"
    assert risk.check_order(S, a, MKT, buy(shares=1000, price="50")).rule == "cash"
    assert risk.check_order(S, acct(holdings={1: 1000}), MKT, OrderRequest("SELL", 1, 2000, D("50"))).rule == "holding"
    assert risk.check_order(S, acct(holdings={1: 1500}), MKT, OrderRequest("SELL", 1, 1500, D("50"))).approved


def test_verdict_lists_every_rule_it_evaluated():
    v = risk.check_order(S, acct(), MKT, buy())
    assert v.approved and [c[0] for c in v.checks][-3:] == ["max_positions", "position_size", "cash"]
    assert all(c[1] for c in v.checks) and v.to_dict()["approved"] is True


# ------------------------------------------------------------------ persistence
def test_settings_are_saved_with_history_and_read_back(engine):
    from aqt.db import session_scope
    from aqt.models import AccountSettings, AccountSettingsHistory, SimAccount
    with session_scope(engine) as s:
        a = SimAccount(name="SYNTHETIC", initial_capital=D(1_000_000))
        s.add(a)
        s.flush()
        save(s, a.id, resolve("CONSERVATIVE"))
        save(s, a.id, resolve("CONSERVATIVE", max_positions=2))
        aid = a.id
    with session_scope(engine) as s:
        assert from_row(s.get(AccountSettings, aid)) == resolve("CONSERVATIVE", max_positions=2)
        hist = s.query(AccountSettingsHistory).filter_by(account_id=aid).order_by(AccountSettingsHistory.id).all()
        assert [h.settings["max_positions"] for h in hist] == [5, 2]
