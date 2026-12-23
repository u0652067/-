"""One simulated trading day of an account (run after the day's data update, e.g. 18:30 Taipei).

Order of work for day d:
  1. fill the orders decided on the previous trading day at the d open, book cash / positions;
  2. snapshot equity at the d close;
  3. exits: stop / target / trailing on the d close -> sell orders for the next open (always allowed);
  4. new decisions from the account's strategy, only with data known at d 18:00, each checked by the Risk
     Manager and written to trade_decisions BEFORE its order; refused decisions are kept too;
  5. nothing worth doing -> one SKIP decision: the system does not trade just to have trades.

Account purpose (system_state `sim_account:<id>`):
  OFFICIAL        trades only a strategy version promoted to WF_REVIEWED or later; otherwise it waits.
  MECHANISM_TEST  runs a baseline strategy to prove the daily machinery works; never strategy evidence.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aqt.data.calendar import expected_trading_day
from aqt.data.pit import DECISION_TIME, at_tpe
from aqt.models import AccountSettings, StrategyVersion, SystemState, TradeDecision
from aqt.research.costs import CostModel
from aqt.research.dataview import DataView
from aqt.research.strategies import make
from aqt.sim import ledger, orders, risk
from aqt.sim.settings import from_row

PURPOSES = ("OFFICIAL", "MECHANISM_TEST")
TRADABLE_STAGES = ("WF_REVIEWED", "PAPER", "ACTIVE")
NOT_EVIDENCE = "MECHANISM_TEST: baseline strategy to check the machinery; not evidence about any strategy"


@dataclass(frozen=True)
class AccountPlan:
    purpose: str
    strategy: str
    params: dict
    strategy_version_id: int | None = None

    def to_dict(self) -> dict:
        return {"purpose": self.purpose, "strategy": self.strategy, "params": self.params,
                "strategy_version_id": self.strategy_version_id}


def set_plan(session: Session, account_id: int, plan: AccountPlan) -> None:
    if plan.purpose not in PURPOSES:
        raise ValueError(f"purpose must be one of {PURPOSES}")
    key = f"sim_account:{account_id}"
    row = session.get(SystemState, key)
    if row is None:
        session.add(SystemState(key=key, value=plan.to_dict()))
    else:
        row.value = plan.to_dict()
    session.flush()


def get_plan(session: Session, account_id: int) -> AccountPlan:
    row = session.get(SystemState, f"sim_account:{account_id}")
    if row is None:
        raise ValueError(f"account {account_id} has no plan")
    return AccountPlan(**row.value)


def safe_mode_on(session: Session) -> bool:
    row = session.get(SystemState, "safe_mode")
    return bool(row and (row.value or {}).get("on"))


def _may_trade(session: Session, plan: AccountPlan) -> tuple[bool, str]:
    if plan.purpose == "MECHANISM_TEST":
        return True, NOT_EVIDENCE
    if plan.strategy_version_id is None:
        return False, "no promoted strategy version assigned: waiting"
    v = session.get(StrategyVersion, plan.strategy_version_id)
    if v is None or v.stage not in TRADABLE_STAGES:
        return False, f"strategy version stage {getattr(v, 'stage', None)} has not passed walk-forward: waiting"
    return True, f"strategy version {v.version} at stage {v.stage}"


def _decide(session: Session, account_id: int, d: date, action: str, sid: int | None, reasoning: str,
            verdict: dict, plan: AccountPlan, settings, inputs: dict, stop=None, target=None) -> TradeDecision:
    td = TradeDecision(account_id=account_id, decided_at=at_tpe(d, DECISION_TIME),
                       data_cutoff_at=at_tpe(d, DECISION_TIME), security_id=sid, action=action,
                       strategy_version_id=plan.strategy_version_id, reasoning=reasoning,
                       analyst_inputs={"plan": plan.to_dict(), **inputs},
                       risk_check={"verdict": verdict, "settings": settings.to_dict()},
                       approved=bool(verdict.get("approved")), planned_stop=stop, planned_target=target)
    session.add(td)
    session.flush()
    return td


def _order(session, account_id, d, td: TradeDecision, side, sid, qty, reason, verdict, plan, stop=None, target=None):
    return orders.place(session, account_id, orders.OrderIntent(
        sid, side, qty, reason, d, decision_id=td.id, strategy_version_id=plan.strategy_version_id,
        stop_price=stop, target_price=target), verdict)


def run_day(session: Session, account_id: int, d: date, cm: CostModel | None = None) -> dict:
    cm = cm or CostModel()
    out = {"date": str(d), "fills": 0, "decisions": 0, "orders": 0, "skipped": None}
    if not expected_trading_day(session, d):
        out["skipped"] = "not a trading day"
        return out
    plan = get_plan(session, account_id)
    settings = from_row(session.get(AccountSettings, account_id))

    for f in orders.fill_open_orders(session, account_id, d, cm):          # 1
        ledger.book_fill(session, f)
        out["fills"] += 1
    ledger.snapshot(session, account_id, d)                                  # 2

    safe = safe_mode_on(session)
    view = DataView(session, d, markets=tuple(plan.params.get("markets", ("TWSE", "TPEX"))))
    eligible = frozenset(view.universe().eligible)
    mkt = risk.MarketContext(safe_mode=safe, eligible=eligible, lot_size=cm.lot_size)
    pos = {p.security_id: p for p in ledger.positions(session, account_id)}
    closes = ledger._closes(session, list(pos), d)
    selling: set[int] = set()

    for sid, p in pos.items():                                               # 3
        hi = ledger.highest_close_since(session, sid, p.opened_at.date(), d) or closes[sid]
        why = risk.exit_signal(settings, Decimal(p.avg_cost), closes[sid], Decimal(hi))
        if why:
            req = risk.OrderRequest("SELL", sid, p.quantity, closes[sid])
            v = risk.check_order(settings, ledger.account_state(session, account_id, d), mkt, req).to_dict()
            reason = f"{why}: close {closes[sid]} vs cost {p.avg_cost} (high {hi})"
            td = _decide(session, account_id, d, "SELL", sid, reason, v, plan, settings, {"exit": why})
            _order(session, account_id, d, td, "SELL", sid, p.quantity, reason, v, plan)
            selling.add(sid)
            out["decisions"] += 1
            out["orders"] += 1

    ok, why_not = _may_trade(session, plan)                                  # 4
    traded = False
    if ok:
        strat = make(plan.strategy, **{k: v for k, v in plan.params.items() if k != "markets"})
        prev = session.scalar(select(SystemState).where(SystemState.key == f"sim_last_day:{account_id}"))
        prev_d = date.fromisoformat(prev.value["date"]) if prev else None
        targets = strat.target_weights(view, {s: p.quantity for s, p in pos.items()}) \
            if strat.is_decision_day(d, prev_d) else None
        if targets is not None:
            for sid in sorted(set(pos) - set(targets) - selling):            # dropped by the strategy
                req = risk.OrderRequest("SELL", sid, pos[sid].quantity, closes[sid])
                v = risk.check_order(settings, ledger.account_state(session, account_id, d), mkt, req).to_dict()
                reason = f"SIGNAL: {plan.strategy} no longer selects it"
                td = _decide(session, account_id, d, "SELL", sid, reason, v, plan, settings, {"targets": len(targets)})
                _order(session, account_id, d, td, "SELL", sid, pos[sid].quantity, reason, v, plan)
                out["decisions"] += 1
                out["orders"] += 1
                traded = True
            reserved = Decimal(0)
            pending: set[int] = set()
            for sid in sorted(set(targets) - set(pos)):
                price = ledger._closes(session, [sid], d)[sid]
                st = ledger.account_state(session, account_id, d, reserved, pending)
                qty = risk.size_buy(settings, st, sid, price, cm.lot_size)
                want = int((Decimal(str(targets[sid])) * st.equity / (price * cm.lot_size)) // 1) * cm.lot_size \
                    if price > 0 else 0
                qty = min(qty, want) if want > 0 else qty
                req = risk.OrderRequest("BUY", sid, max(qty, cm.lot_size), price)
                v = risk.check_order(settings, st, mkt, req).to_dict()
                if qty <= 0 and v["approved"]:  # every other rule passed, but not even one board lot fits
                    v = {**v, "approved": False, "rule": "position_size",
                         "detail": "per-stock budget or available cash below one board lot"}
                stop = (price * (1 - settings.stop_loss_pct)).quantize(Decimal("0.01"))
                target = None if settings.take_profit_pct is None else \
                    (price * (1 + settings.take_profit_pct)).quantize(Decimal("0.01"))
                reason = f"SIGNAL: {plan.strategy} selects it (target weight {targets[sid]:.4f})"
                td = _decide(session, account_id, d, "BUY", sid, reason, v, plan, settings,
                             {"target_weight": targets[sid]}, stop, target)
                out["decisions"] += 1
                if v["approved"]:
                    _order(session, account_id, d, td, "BUY", sid, req.shares, reason, v, plan, stop, target)
                    reserved += price * req.shares * (1 + risk.BUY_COST_RESERVE)
                    pending.add(sid)
                    out["orders"] += 1
                    traded = True
    if not traded and not selling:                                           # 5
        reason = why_not if not ok else ("safe mode: no new positions" if safe else "no opportunity today")
        _decide(session, account_id, d, "SKIP", None, reason, {"approved": True}, plan, settings, {})
        out["decisions"] += 1
        out["skipped"] = reason
    key = f"sim_last_day:{account_id}"
    row = session.get(SystemState, key)
    if row is None:
        session.add(SystemState(key=key, value={"date": str(d)}))
    else:
        row.value = {"date": str(d)}
    session.flush()
    return out
