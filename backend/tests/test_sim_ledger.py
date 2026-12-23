"""PHASE 3-3: cash ledger with T+2 settlement, positions, closed trades, equity snapshots and capital
conservation. SYNTHETIC data."""
from datetime import datetime, time
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from aqt.data.pit import TPE
from aqt.db import session_scope
from aqt.models import CashLedger, ClosedTrade, Position, SimAccount
from aqt.research.costs import CostModel
from aqt.sim import ledger
from aqt.sim.orders import OrderIntent, fill_open_orders, place
from aqt.sim.settings import RiskSettings
from tests.fixtures.sim_market import DAYS, make

NO_SLIP = CostModel(slippage_tiers=((0, 0),))
OK = {"approved": True}


def _open(engine, capital=1_000_000):
    with session_scope(engine) as s:
        return ledger.open_account(s, "SYNTHETIC", D(capital), RiskSettings(),
                                   datetime.combine(DAYS[0], time(9), tzinfo=TPE))


def _trade(engine, aid, sid, side, qty, decide, reason="SIGNAL: SYNTHETIC", cm=NO_SLIP):
    with session_scope(engine) as s:
        place(s, aid, OrderIntent(sid, side, qty, reason, DAYS[decide]), OK)
    with session_scope(engine) as s:
        for f in fill_open_orders(s, aid, DAYS[decide + 1], cm):
            ledger.book_fill(s, f)


def test_only_simulation_accounts_can_exist(engine):
    with pytest.raises(IntegrityError), session_scope(engine) as s:
        s.add(SimAccount(name="x", mode="LIVE", initial_capital=D(1)))


def test_buy_then_sell_books_cash_position_and_one_closed_trade(engine):
    aid = _open(engine)
    ids = make(engine, {"3001": {8: (110.0, 110.0, 1_000_000)}})
    _trade(engine, aid, ids["3001"], "BUY", 5000, 5)                  # day 6 @100: -500,712
    with session_scope(engine) as s:
        p = s.get(Position, (aid, ids["3001"]))
        assert p.quantity == 5000 and p.avg_cost == D("100.1424")      # cost incl. the buy commission
        assert ledger.cash_balance(s, aid) == D(1_000_000 - 500_712)
        assert ledger.unsettled(s, aid, DAYS[6]) == {"payable": D(500_712), "receivable": D(0)}
        assert ledger.unsettled(s, aid, DAYS[8]) == {"payable": D(0), "receivable": D(0)}   # T+2 settled
    _trade(engine, aid, ids["3001"], "SELL", 5000, 7, reason="TARGET: SYNTHETIC")  # day 8 @110
    with session_scope(engine) as s:
        assert s.get(Position, (aid, ids["3001"])) is None
        (t,) = s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == aid)).all()
        assert t.exit_reason == "TARGET" and t.quantity == 5000
        assert t.net_pnl == D(550_000 - 783 - 1650) - D("500712.00")     # 46,855 after every cost
        assert ledger.cash_balance(s, aid) == D(1_000_000) + t.net_pnl
        types = [r.entry_type for r in s.scalars(select(CashLedger).where(CashLedger.account_id == aid)
                                                 .order_by(CashLedger.id))]
        assert types == ["DEPOSIT", "BUY", "SELL"]


def test_settlement_date_skips_weekends_and_holidays(engine):
    from aqt.models import TradingCalendar
    with session_scope(engine) as s:
        fri = DAYS[4]                                   # 2024-01-05 is a Friday
        assert ledger.settlement_date(s, fri) == DAYS[6]
        s.add(TradingCalendar(market="TWSE", cal_date=DAYS[5], is_trading_day=False, source="SYNTHETIC"))
        s.flush()
        assert ledger.settlement_date(s, fri) == DAYS[7]


def test_capital_is_conserved_through_partial_sells_and_losses(engine):
    aid = _open(engine, 2_000_000)
    ids = make(engine, {"3002": {i: (90.0, 90.0, 1_000_000) for i in range(10, 40)},
                        "3003": {i: (120.0, 120.0, 1_000_000) for i in range(12, 40)}})
    cm = CostModel()                                             # real slippage tiers
    _trade(engine, aid, ids["3002"], "BUY", 4000, 5, cm=cm)
    _trade(engine, aid, ids["3003"], "BUY", 3000, 6, cm=cm)
    _trade(engine, aid, ids["3002"], "SELL", 2000, 11, reason="STOP: SYNTHETIC", cm=cm)
    for d in (9, 13, 20):
        with session_scope(engine) as s:
            snap = ledger.snapshot(s, aid, DAYS[d])
            lhs = D(snap.cash) + D(snap.market_value)
            rhs = D(2_000_000) + D(snap.realized_pnl) + D(snap.unrealized_pnl)
            assert abs(lhs - rhs) <= 1, (d, lhs, rhs)            # rounding of avg_cost only
    with session_scope(engine) as s:
        snap = ledger.snapshot(s, aid, DAYS[20])
        assert D(snap.realized_pnl) < 0 and D(snap.unrealized_pnl) > 0
        assert s.get(Position, (aid, ids["3002"])).quantity == 2000
        stop = s.scalar(select(ClosedTrade.exit_reason).where(ClosedTrade.account_id == aid))
        assert stop == "STOP"


def test_snapshot_tracks_peak_and_drawdown_and_feeds_the_risk_state(engine):
    aid = _open(engine)
    ids = make(engine, {"3004": {**{i: (100.0, 100.0, 1_000_000) for i in range(0, 10)},
                                 **{i: (90.0, 90.0, 1_000_000) for i in range(10, 40)}}})
    _trade(engine, aid, ids["3004"], "BUY", 5000, 5)
    with session_scope(engine) as s:
        ledger.snapshot(s, aid, DAYS[9])
        low = ledger.snapshot(s, aid, DAYS[10])
        assert D(low.drawdown_pct) > 0 and D(low.peak_equity) >= D(low.total_equity)
        st = ledger.account_state(s, aid, DAYS[11])
        assert st.prev_equity == D(low.total_equity) and st.holdings == {ids["3004"]: 5000}
        assert st.peak_equity == D(low.peak_equity)


def test_cash_ledger_is_append_only(engine):
    aid = _open(engine)
    for sql in ("UPDATE cash_ledger SET amount = 0", "DELETE FROM cash_ledger"):
        with pytest.raises(DBAPIError), engine.begin() as c:
            c.execute(text(sql))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM cash_ledger WHERE account_id=:a"), {"a": aid}).scalar() == 1
