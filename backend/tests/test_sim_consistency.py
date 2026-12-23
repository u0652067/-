"""PHASE 3-6: the simulated account and the PHASE 2 backtest engine execute the same order the same way.

Every fill of a simulated run (and every order that expired) is replayed through the backtest engine's own
fill routine for the same security, side, quantity, decision day and fill day; shares, price, commission, tax
and the refusal reason must be identical. SYNTHETIC market (seeded factory)."""
from datetime import datetime, time
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from aqt.data import pipeline
from aqt.data.pit import MARKET_OPEN_TIME, TPE, at_tpe
from aqt.data.tradability import blocked_securities
from aqt.db import session_scope
from aqt.jobs.runtime import set_state
from aqt.models import DailyPrice, Fill, Order, OrderEvent
from aqt.research.engine import BacktestConfig, Backtester
from aqt.research.engine import Order as BtOrder
from aqt.research.strategies import make
from aqt.sim import daily, ledger, orders
from aqt.sim.settings import resolve

READY = {"technical_backtest_ready": True, "fundamental_backtest_ready": False, "coverage_complete": True,
         "quality_status": "REVIEWED_WITH_EXCLUSIONS", "window": "2019-01-01..2099-12-31"}


@pytest.fixture()
def market(engine, fetcher, synthetic_market):
    m = synthetic_market
    pipeline.backfill(engine, m.dates[0], m.dates[-1], fetcher)
    set_state(engine, "data_readiness", READY)
    return m


def test_every_simulated_execution_matches_the_backtest_engine(engine, market):
    m = market
    with session_scope(engine) as s:
        aid = ledger.open_account(s, "SYNTHETIC", D(5_000_000), resolve("AGGRESSIVE", stop_loss_pct="0.02",
                                                                         take_profit_pct="0.03"),
                                  datetime.combine(m.dates[60], time(9), tzinfo=TPE))
        daily.set_plan(s, aid, daily.AccountPlan("MECHANISM_TEST", "ew_liquid_baseline", {"top_n": 5, "rebalance": "week"}))
    for d in m.dates[61:99]:
        with session_scope(engine) as s:
            daily.run_day(s, aid, d)
    checked = 0
    with session_scope(engine) as s:
        bt = Backtester(s, make("cash_baseline"), BacktestConfig(m.dates[61], m.dates[-1]))
        for o in s.scalars(select(Order).where(Order.account_id == aid, Order.status != "REJECTED")
                           .order_by(Order.id)):
            evs = {e.event_type: e for e in s.scalars(select(OrderEvent).where(OrderEvent.order_id == o.id))}
            if "ACCEPTED" in evs and len(evs) == 2:
                continue                                         # still waiting for its open (last day)
            d0 = orders.decided_on(s, o)
            final = evs.get("FILLED") or evs.get("PARTIALLY_FILLED") or evs.get("EXPIRED")
            fill_day = datetime.fromisoformat(str(final.event_time)).astimezone(TPE).date()
            bar = s.scalar(select(DailyPrice).where(DailyPrice.security_id == o.security_id,
                                                    DailyPrice.trade_date == fill_day))
            blocked = blocked_securities(s, fill_day, at_tpe(fill_day, MARKET_OPEN_TIME), include_upcoming=False)
            r = bt._fill(BtOrder(o.security_id, o.side, o.quantity, d0), fill_day, bar, blocked)
            if "EXPIRED" in evs:
                assert not r.filled and r.reason == evs["EXPIRED"].detail["reason"]
            else:
                f = s.scalar(select(Fill).where(Fill.order_id == o.id))
                assert r.filled and (r.shares, r.price, r.commission, r.tax) == (f.quantity, D(f.fill_price),
                                                                                 D(f.commission), D(f.tax))
            checked += 1
    assert checked >= 10


def test_backtest_risk_exits_decide_exactly_like_a_simulated_account():
    """The research engine's stop / trailing rule and the account's exit_signal agree on every case of a grid
    (no take-profit, which strategies do not have)."""
    from itertools import product
    from aqt.research.engine import risk_exit
    from aqt.sim.risk import exit_signal
    prices = [D(x) for x in ("90", "92.9", "93", "93.1", "100", "100.2", "108", "110", "119.9", "120", "125")]
    for stop, trail in product(("0.02", "0.07", "0.10"), (None, "0.05", "0.10")):
        st = resolve("BALANCED", stop_loss_pct=stop, take_profit_pct=None, trailing_stop_pct=trail)
        for avg, close, peak in product((D("100"), D("100.1425")), prices, prices):
            if peak < close:
                continue
            want = exit_signal(st, avg, close, peak)
            got = risk_exit(D(stop), D(trail) if trail else None, avg, close, peak)
            assert got == want, (stop, trail, avg, close, peak)
