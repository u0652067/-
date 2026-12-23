"""Cash ledger (T+2 settlement dates), positions and closed trades of a simulated account.

Conservation: cash + market value = initial capital + realized P&L + unrealized P&L, where every cost
(commission, tax, slippage) is already inside the cash flows. Win rate is computed only from closed trades."""
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aqt.data.calendar import expected_trading_day
from aqt.data.pit import DECISION_TIME, at_tpe
from aqt.models import CashLedger, ClosedTrade, DailyPrice, EquitySnapshot, Fill, Order, Position, SimAccount
from aqt.sim.risk import AccountState
from aqt.sim.settings import RiskSettings, save

EXIT_REASONS = ("STOP", "TARGET", "TRAIL", "SIGNAL", "RISK", "TIME")


def settlement_date(session: Session, d: date, n: int = 2) -> date:
    """The n-th trading day after d (T+2 settlement)."""
    out, k = d, 0
    while k < n:
        out += timedelta(days=1)
        if expected_trading_day(session, out):
            k += 1
    return out


def open_account(session: Session, name: str, capital: Decimal, settings: RiskSettings, at: datetime) -> int:
    """SIMULATION account only (the database refuses any other mode)."""
    a = SimAccount(name=name, mode="SIMULATION", initial_capital=capital, status="RUNNING", started_at=at)
    session.add(a)
    session.flush()
    save(session, a.id, settings, changed_by="user")
    session.add(CashLedger(account_id=a.id, entry_time=at, entry_type="DEPOSIT", amount=capital,
                           balance_after=capital, settlement_date=at.date()))
    session.flush()
    return a.id


def cash_balance(session: Session, account_id: int) -> Decimal:
    last = session.scalar(select(CashLedger).where(CashLedger.account_id == account_id)
                          .order_by(CashLedger.id.desc()).limit(1))
    return Decimal(last.balance_after) if last else Decimal(0)


def unsettled(session: Session, account_id: int, on: date) -> dict:
    """Cash flows booked but not yet settled on `on`: {'payable': buys, 'receivable': sells} (positive numbers)."""
    rows = session.execute(select(CashLedger.entry_type, func.sum(CashLedger.amount))
                           .where(CashLedger.account_id == account_id, CashLedger.settlement_date > on,
                                  CashLedger.entry_type.in_(("BUY", "SELL")))
                           .group_by(CashLedger.entry_type)).all()
    d = {k: Decimal(v) for k, v in rows}
    return {"payable": -d.get("BUY", Decimal(0)), "receivable": d.get("SELL", Decimal(0))}


def _exit_reason(order: Order) -> str:
    tag = (order.reason or "").split(":", 1)[0].strip().upper()
    return tag if tag in EXIT_REASONS else "SIGNAL"


def book_fill(session: Session, fill: Fill) -> None:
    """Cash entry (T+2 settlement date), position update and, on a sell, the closed trade."""
    bal = cash_balance(session, fill.account_id) + Decimal(fill.net_amount)
    session.add(CashLedger(account_id=fill.account_id, entry_time=fill.fill_time, entry_type=fill.side,
                           amount=fill.net_amount, balance_after=bal, fill_id=fill.id,
                           settlement_date=settlement_date(session, fill.fill_time.date())))
    order = session.get(Order, fill.order_id)
    pos = session.get(Position, (fill.account_id, fill.security_id))
    if fill.side == "BUY":
        cost = Decimal(fill.gross_amount) + Decimal(fill.commission)
        if pos is None:
            session.add(Position(account_id=fill.account_id, security_id=fill.security_id, quantity=fill.quantity,
                                 avg_cost=(cost / fill.quantity).quantize(Decimal("0.0001")), opened_at=fill.fill_time,
                                 stop_price=order.stop_price, target_price=order.target_price,
                                 strategy_version_id=order.strategy_version_id))
        else:
            total = Decimal(pos.avg_cost) * pos.quantity + cost
            pos.quantity += fill.quantity
            pos.avg_cost = (total / pos.quantity).quantize(Decimal("0.0001"))
    else:
        if pos is None or pos.quantity < fill.quantity:
            raise ValueError(f"sell fill {fill.id} exceeds the position")
        entry_cost = (Decimal(pos.avg_cost) * fill.quantity).quantize(Decimal("0.01"))
        proceeds = Decimal(fill.net_amount)
        entry_fills = list(session.scalars(
            select(Fill.id).where(Fill.account_id == fill.account_id, Fill.security_id == fill.security_id,
                                  Fill.side == "BUY", Fill.fill_time >= pos.opened_at, Fill.fill_time <= fill.fill_time)))
        session.add(ClosedTrade(
            account_id=fill.account_id, security_id=fill.security_id, strategy_version_id=pos.strategy_version_id,
            entry_time=pos.opened_at, exit_time=fill.fill_time, quantity=fill.quantity, entry_cost=entry_cost,
            exit_proceeds=proceeds, total_costs=Decimal(fill.commission) + Decimal(fill.tax),
            net_pnl=proceeds - entry_cost, return_pct=((proceeds - entry_cost) / entry_cost).quantize(Decimal("0.000001")),
            holding_days=(fill.fill_time.date() - pos.opened_at.date()).days, exit_reason=_exit_reason(order),
            entry_fill_ids=entry_fills, exit_fill_ids=[fill.id]))
        pos.quantity -= fill.quantity
        if pos.quantity == 0:
            session.delete(pos)
    session.flush()


def _closes(session: Session, sids, d: date) -> dict[int, Decimal]:
    if not sids:
        return {}
    known_by = at_tpe(d, DECISION_TIME)
    out = {}
    for sid in sids:
        c = session.scalar(select(DailyPrice.close).where(DailyPrice.security_id == sid, DailyPrice.trade_date <= d,
                                                          DailyPrice.available_at <= known_by,
                                                          DailyPrice.close.is_not(None))
                           .order_by(DailyPrice.trade_date.desc()).limit(1))
        out[sid] = Decimal(c) if c is not None else Decimal(0)
    return out


def highest_close_since(session: Session, sid: int, since: date, d: date) -> Decimal | None:
    return session.scalar(select(func.max(DailyPrice.close)).where(
        DailyPrice.security_id == sid, DailyPrice.trade_date.between(since, d),
        DailyPrice.available_at <= at_tpe(d, DECISION_TIME)))


def positions(session: Session, account_id: int) -> list[Position]:
    return list(session.scalars(select(Position).where(Position.account_id == account_id, Position.quantity > 0)
                                .order_by(Position.security_id)))


def snapshot(session: Session, account_id: int, d: date, benchmark_close: Decimal | None = None) -> EquitySnapshot:
    """End-of-day equity at the `d` close (recomputed and replaced if the day is snapshotted again)."""
    pos = positions(session, account_id)
    closes = _closes(session, [p.security_id for p in pos], d)
    cash = cash_balance(session, account_id)
    mv = sum((closes[p.security_id] * p.quantity for p in pos), Decimal(0))
    unreal = sum(((closes[p.security_id] - Decimal(p.avg_cost)) * p.quantity for p in pos), Decimal(0))
    realized = session.scalar(select(func.coalesce(func.sum(ClosedTrade.net_pnl), 0))
                              .where(ClosedTrade.account_id == account_id)) or Decimal(0)
    equity = cash + mv
    prev_peak = session.scalar(select(func.max(EquitySnapshot.peak_equity)).where(
        EquitySnapshot.account_id == account_id, EquitySnapshot.snap_date < d))
    peak = max(Decimal(prev_peak) if prev_peak is not None else
               Decimal(session.get(SimAccount, account_id).initial_capital), equity)
    row = session.get(EquitySnapshot, (account_id, d)) or EquitySnapshot(account_id=account_id, snap_date=d)
    row.cash, row.market_value, row.total_equity = cash, mv, equity
    row.realized_pnl, row.unrealized_pnl, row.peak_equity = Decimal(realized), unreal, peak
    row.drawdown_pct = ((peak - equity) / peak).quantize(Decimal("0.000001")) if peak > 0 else Decimal(0)
    row.benchmark_close = benchmark_close
    session.merge(row)
    session.flush()
    return row


def account_state(session: Session, account_id: int, d: date, reserved: Decimal = Decimal(0),
                  pending_buys=frozenset()) -> AccountState:
    """What the Risk Manager sees at the `d` decision: equity at the d close, the previous snapshot and peak."""
    pos = positions(session, account_id)
    closes = _closes(session, [p.security_id for p in pos], d)
    cash = cash_balance(session, account_id)
    values = {p.security_id: closes[p.security_id] * p.quantity for p in pos}
    equity = cash + sum(values.values(), Decimal(0))
    prev = session.scalar(select(EquitySnapshot).where(EquitySnapshot.account_id == account_id,
                                                       EquitySnapshot.snap_date < d)
                          .order_by(EquitySnapshot.snap_date.desc()).limit(1))
    initial = Decimal(session.get(SimAccount, account_id).initial_capital)
    prev_eq = Decimal(prev.total_equity) if prev else initial
    peak = max(Decimal(prev.peak_equity) if prev else initial, equity)
    return AccountState(equity=equity, available_cash=cash - reserved, prev_equity=prev_eq, peak_equity=peak,
                        holdings={p.security_id: p.quantity for p in pos}, holding_values=values,
                        pending_buys=frozenset(pending_buys))
