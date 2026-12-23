"""Read-only views of the simulated accounts (CLI and API). Every figure is net of all costs."""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aqt.models import ClosedTrade, EquitySnapshot, Position, Security, SimAccount, SystemState, TradeDecision
from aqt.sim import ledger


def _f(x):
    return None if x is None else float(x)


def performance(s: Session, account_id: int) -> dict:
    """Win rate and expectancy from closed trades only (open positions never count as wins)."""
    trades = list(s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == account_id)))
    wins = [t for t in trades if Decimal(t.net_pnl) > 0]
    losses = [t for t in trades if Decimal(t.net_pnl) <= 0]
    gross_win = sum((Decimal(t.net_pnl) for t in wins), Decimal(0))
    gross_loss = -sum((Decimal(t.net_pnl) for t in losses), Decimal(0))
    snaps = list(s.scalars(select(EquitySnapshot).where(EquitySnapshot.account_id == account_id)
                           .order_by(EquitySnapshot.snap_date)))
    initial = Decimal(s.get(SimAccount, account_id).initial_capital)
    last = snaps[-1] if snaps else None
    return {
        "closed_trades": len(trades), "win_rate": len(wins) / len(trades) if trades else None,
        "avg_win": _f(gross_win / len(wins)) if wins else None,
        "avg_loss": _f(-gross_loss / len(losses)) if losses else None,
        "profit_factor": _f(gross_win / gross_loss) if gross_loss > 0 else None,
        "expectancy_per_trade": _f(sum((Decimal(t.net_pnl) for t in trades), Decimal(0)) / len(trades)) if trades else None,
        "total_return": _f(Decimal(last.total_equity) / initial - 1) if last else 0.0,
        "max_drawdown": _f(max((Decimal(x.drawdown_pct) for x in snaps), default=Decimal(0))),
        "costs_total": _f(sum((Decimal(t.total_costs) for t in trades), Decimal(0))),
        "net_of_costs": True,
    }


def status(s: Session) -> list[dict]:
    out = []
    for a in s.scalars(select(SimAccount).order_by(SimAccount.id)):
        plan = s.get(SystemState, f"sim_account:{a.id}")
        last = s.scalar(select(EquitySnapshot).where(EquitySnapshot.account_id == a.id)
                        .order_by(EquitySnapshot.snap_date.desc()).limit(1))
        pos = [{"security_id": p.security_id, "code": s.scalar(select(Security.code).where(Security.id == p.security_id)),
                "quantity": p.quantity, "avg_cost": _f(p.avg_cost)} for p in ledger.positions(s, a.id)]
        latest = s.scalar(select(TradeDecision).where(TradeDecision.account_id == a.id)
                          .order_by(TradeDecision.id.desc()).limit(1))
        out.append({"account_id": a.id, "name": a.name, "mode": a.mode, "status": a.status,
                    "purpose": (plan.value or {}).get("purpose") if plan else None,
                    "initial_capital": _f(a.initial_capital), "cash": _f(ledger.cash_balance(s, a.id)),
                    "latest_equity": None if last is None else {"date": str(last.snap_date),
                                                                "total": _f(last.total_equity),
                                                                "drawdown": _f(last.drawdown_pct)},
                    "positions": pos, "performance": performance(s, a.id),
                    "latest_decision": None if latest is None else {"action": latest.action,
                                                                    "reasoning": latest.reasoning,
                                                                    "decided_at": str(latest.decided_at)}})
    return out
