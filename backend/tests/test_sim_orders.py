"""PHASE 3-2: simulated orders and fills (accepted != filled; T+1 open; shared fill rules). SYNTHETIC data."""
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from aqt.db import session_scope
from aqt.models import Fill, Order, OrderEvent, SimAccount
from aqt.research.costs import CostModel
from aqt.sim.orders import OrderIntent, fill_open_orders, place
from tests.fixtures.sim_market import DAYS, make

NO_SLIP = CostModel(slippage_tiers=((0, 0),))
OK = {"approved": True, "rule": None, "detail": "", "checks": []}


@pytest.fixture()
def account(engine):
    with session_scope(engine) as s:
        a = SimAccount(name="SYNTHETIC", initial_capital=D(1_000_000))
        s.add(a)
        s.flush()
        return a.id


def _place(engine, aid, sid, side="BUY", qty=5000, day=5, verdict=OK):
    with session_scope(engine) as s:
        return place(s, aid, OrderIntent(sid, side, qty, "SYNTHETIC test reason", DAYS[day]), verdict).id


def _fill(engine, aid, day, cm=NO_SLIP):
    with session_scope(engine) as s:
        return [(f.quantity, f.fill_price, f.commission, f.tax, f.net_amount) for f in
                fill_open_orders(s, aid, DAYS[day], cm)]


def _order(engine, oid):
    with session_scope(engine) as s:
        o = s.get(Order, oid)
        return o.status, o.filled_quantity, o.reject_reason, [
            (e.event_type, e.detail) for e in s.scalars(select(OrderEvent).where(OrderEvent.order_id == oid)
                                                        .order_by(OrderEvent.id))]


def test_accepted_order_fills_at_the_next_open_with_known_costs(engine, account):
    ids = make(engine, {"2001": {6: (100.0, 105.0, 1_000_000)}})
    oid = _place(engine, account, ids["2001"])
    assert _fill(engine, account, 5) == []                       # decided on day 5: not filled on day 5
    assert _order(engine, oid)[0] == "ACCEPTED"
    (q, p, com, tax, net), = _fill(engine, account, 6)
    assert (q, p, com, tax, net) == (5000, D("100"), D("712"), D("0"), D("-500712"))  # 500,000 * 0.1425% = 712
    st, filled, _, ev = _order(engine, oid)
    assert st == "FILLED" and filled == 5000 and [e for e, _ in ev] == ["NEW", "ACCEPTED", "FILLED"]


def test_sell_pays_commission_and_tax(engine, account):
    ids = make(engine, {"2002": {6: (110.0, 110.0, 1_000_000)}})
    _place(engine, account, ids["2002"], "SELL", 5000)
    (q, p, com, tax, net), = _fill(engine, account, 6)
    assert (p, com, tax, net) == (D("110"), D("783"), D("1650"), D("550000") - 783 - 1650)


def test_limit_up_open_cannot_be_bought_and_the_order_expires(engine, account):
    ids = make(engine, {"2003": {6: (110.0, 110.0, 1_000_000)}})   # opens at +10% = limit up
    oid = _place(engine, account, ids["2003"])
    assert _fill(engine, account, 6) == []
    st, filled, _, ev = _order(engine, oid)
    assert st == "EXPIRED" and filled == 0 and ev[-1][1]["reason"] == "limit_up_at_open"
    assert _fill(engine, account, 7) == []                        # a day order does not come back


def test_rejected_order_is_recorded_and_never_filled(engine, account):
    ids = make(engine, {"2004": {}})
    verdict = {"approved": False, "rule": "max_positions", "detail": "8 positions already", "checks": []}
    oid = _place(engine, account, ids["2004"], verdict=verdict)
    assert _fill(engine, account, 6) == []
    st, _, why, ev = _order(engine, oid)
    assert st == "REJECTED" and why.startswith("max_positions") and ev[-1][1]["risk"]["rule"] == "max_positions"


def test_participation_cap_gives_a_partial_fill_and_slippage_moves_the_price(engine, account):
    ids = make(engine, {"2005": {i: (100.0, 100.0, 100_000) for i in range(40)}})
    oid = _place(engine, account, ids["2005"], qty=20000)
    (q, p, com, tax, net), = _fill(engine, account, 6, CostModel())  # 5% of 100,000 = 5,000 shares
    assert q == 5000 and p > D("100")                                  # BUY slippage is against us
    st, filled, _, ev = _order(engine, oid)
    assert st == "PARTIALLY_FILLED" and filled == 5000 and ev[-1][1]["partial_of"] == 20000


def test_fills_and_order_events_are_append_only_and_hash_chained(engine, account):
    ids = make(engine, {"2006": {}})
    oid = _place(engine, account, ids["2006"])
    _fill(engine, account, 6)
    with engine.connect() as c:
        rows = c.execute(text("SELECT prev_hash, row_hash FROM order_events ORDER BY id")).all()
        assert all(r.row_hash for r in rows) and all(b.prev_hash == a.row_hash for a, b in zip(rows, rows[1:]))
    for sql in ("UPDATE fills SET fill_price = 1", "DELETE FROM fills", "UPDATE order_events SET detail = '{}'"):
        with pytest.raises(DBAPIError), engine.begin() as c:
            c.execute(text(sql))
    with pytest.raises(DBAPIError), engine.begin() as c:
        c.execute(text("UPDATE orders SET reason = 'rewritten' WHERE id = :i"), {"i": oid})
