"""Simulated orders and fills. Accepted != filled: an order placed after the T close is filled (or not) at the
T+1 open with the PHASE 2 fill rules (`costs.simulate_open_fill`): price limits at the open, restrictions in
force before the open, a participation cap on the average volume up to the decision day, tiered slippage,
ticks, board lots, commission and tax. Orders are day orders: what is not filled at that open expires.

Every order and every state change is recorded (order_events, hash-chained); fills are append-only."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aqt.data.pit import DECISION_TIME, MARKET_OPEN_TIME, at_tpe
from aqt.data.tradability import blocked_securities
from aqt.models import DailyPrice, Fill, Order, OrderEvent, Security
from aqt.research.costs import CostModel, simulate_open_fill
from aqt.research.engine import NO_TRADE_BLOCKS

PRICE_SOURCE = "DAILY_OPEN"  # official end-of-day data; not a real-time quote


@dataclass(frozen=True)
class OrderIntent:
    security_id: int
    side: str
    quantity: int
    reason: str
    decided_on: date
    decision_id: int | None = None
    strategy_version_id: int | None = None
    stop_price: Decimal | None = None
    target_price: Decimal | None = None
    market_regime: str | None = None


def _event(session: Session, order: Order, kind: str, detail: dict, at: datetime | None = None) -> None:
    ev = OrderEvent(order_id=order.id, event_type=kind, detail=detail)
    if at is not None:
        ev.event_time = at
    session.add(ev)


def place(session: Session, account_id: int, intent: OrderIntent, verdict: dict) -> Order:
    """Record the order. Approved by the Risk Manager -> ACCEPTED; refused -> REJECTED with the rule."""
    approved = bool(verdict.get("approved"))
    o = Order(account_id=account_id, decision_id=intent.decision_id, security_id=intent.security_id,
              side=intent.side, order_type="MARKET", time_in_force="ROD", quantity=intent.quantity,
              status="ACCEPTED" if approved else "REJECTED",
              reject_reason=None if approved else f"{verdict.get('rule')}: {verdict.get('detail')}",
              strategy_version_id=intent.strategy_version_id, reason=intent.reason, stop_price=intent.stop_price,
              target_price=intent.target_price, market_regime=intent.market_regime)
    session.add(o)
    session.flush()
    at = at_tpe(intent.decided_on, DECISION_TIME)
    _event(session, o, "NEW", {"decided_on": str(intent.decided_on), "fill_at": "next trading day open"}, at)
    _event(session, o, o.status, {"risk": verdict}, at)
    session.flush()
    return o


def _liquidity(session: Session, sid: int, decided_on: date, lookback: int = 20) -> tuple[float | None, float | None]:
    known_by = at_tpe(decided_on, DECISION_TIME)
    rows = session.execute(select(DailyPrice.volume, DailyPrice.turnover)
                           .where(DailyPrice.security_id == sid, DailyPrice.trade_date <= decided_on,
                                  DailyPrice.available_at <= known_by)
                           .order_by(DailyPrice.trade_date.desc()).limit(lookback)).all()
    if not rows:
        return None, None
    return float(sum(v for v, _ in rows) / len(rows)), float(sum(t for _, t in rows) / len(rows))


def decided_on(session: Session, order: Order) -> date:
    ev = session.scalar(select(OrderEvent).where(OrderEvent.order_id == order.id, OrderEvent.event_type == "NEW"))
    return date.fromisoformat(ev.detail["decided_on"])


def fill_open_orders(session: Session, account_id: int, fill_date: date, cm: CostModel | None = None) -> list[Fill]:
    """Fill every ACCEPTED order of the account decided before `fill_date` at the `fill_date` open."""
    cm = cm or CostModel()
    orders = session.scalars(select(Order).where(Order.account_id == account_id, Order.status == "ACCEPTED")
                             .order_by(Order.id)).all()
    if not orders:
        return []
    blocked = blocked_securities(session, fill_date, at_tpe(fill_date, MARKET_OPEN_TIME), include_upcoming=False)
    out: list[Fill] = []
    for o in orders:
        d0 = decided_on(session, o)
        if d0 >= fill_date:
            continue  # decided today: fills at the next open
        bar = session.scalar(select(DailyPrice).where(DailyPrice.security_id == o.security_id,
                                                      DailyPrice.trade_date == fill_date))
        stype = session.scalar(select(Security.security_type).where(Security.id == o.security_id)) or "STOCK"
        vol, turnover = _liquidity(session, o.security_id, d0)
        r = simulate_open_fill(cm, o.side, o.quantity, bar.open if bar else None, bar.limit_up if bar else None,
                               bar.limit_down if bar else None, vol, turnover, blocked.get(o.security_id),
                               NO_TRADE_BLOCKS, stype == "ETF")
        at = at_tpe(fill_date, MARKET_OPEN_TIME)
        if not r.filled:
            o.status = "EXPIRED"
            _event(session, o, "EXPIRED", {"fill_date": str(fill_date), "reason": r.reason, **r.detail}, at)
            continue
        gross = (r.price * r.shares).quantize(Decimal("1"))
        sign = -1 if o.side == "BUY" else 1
        net = sign * gross - r.commission - r.tax
        f = Fill(order_id=o.id, account_id=account_id, security_id=o.security_id, side=o.side, fill_time=at,
                 reference_price=bar.open, fill_price=r.price, quantity=r.shares, gross_amount=gross,
                 commission=r.commission, tax=r.tax, slippage_cost=r.slippage_cost.quantize(Decimal("0.0001")),
                 net_amount=net, price_source=PRICE_SOURCE, price_delay_seconds=None)
        session.add(f)
        session.flush()
        o.filled_quantity = r.shares
        o.status = "FILLED" if r.shares >= o.quantity else "PARTIALLY_FILLED"
        _event(session, o, o.status, {"fill_id": f.id, "fill_date": str(fill_date), "shares": r.shares,
                                      "price": str(r.price), **r.detail}, at)
        out.append(f)
    session.flush()
    return out
