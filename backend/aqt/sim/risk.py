"""Risk Manager: hard rules checked before every simulated order. Pure functions; the AI cannot override them.

A refused order is not an error: the verdict says which rule refused it, and the caller records it."""
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal

from aqt.data import tw_rules
from aqt.sim.settings import RiskSettings

# rough buy-side cost reserve used for sizing and the cash check (commission + worst slippage tier)
BUY_COST_RESERVE = tw_rules.COMMISSION_RATE + Decimal("0.008")


@dataclass(frozen=True)
class AccountState:
    equity: Decimal                 # cash + market value at the decision close (net of nothing)
    available_cash: Decimal         # cash minus unsettled buy obligations and cash reserved by open buy orders
    prev_equity: Decimal            # equity at the previous trading day's close
    peak_equity: Decimal            # highest end-of-day equity so far
    holdings: dict = field(default_factory=dict)  # security_id -> shares held (incl. shares bought, unsettled)
    holding_values: dict = field(default_factory=dict)  # security_id -> market value at the decision close
    pending_buys: frozenset = frozenset()          # security_ids with an open buy order


@dataclass(frozen=True)
class OrderRequest:
    side: str              # BUY | SELL
    security_id: int
    shares: int
    price: Decimal         # reference price at the decision (T close); the fill happens at the T+1 open


@dataclass(frozen=True)
class MarketContext:
    safe_mode: bool
    eligible: frozenset    # tradable universe for new buys at the decision time
    lot_size: int = tw_rules.LOT_SIZE


@dataclass
class Verdict:
    approved: bool
    rule: str | None = None        # first rule that refused, None when approved
    detail: str = ""
    checks: list = field(default_factory=list)  # every rule evaluated, in order: [rule, passed, note]

    def to_dict(self) -> dict:
        return {"approved": self.approved, "rule": self.rule, "detail": self.detail, "checks": self.checks}


def daily_loss(acct: AccountState) -> Decimal:
    return Decimal(0) if acct.prev_equity <= 0 else (acct.prev_equity - acct.equity) / acct.prev_equity


def drawdown(acct: AccountState) -> Decimal:
    return Decimal(0) if acct.peak_equity <= 0 else (acct.peak_equity - acct.equity) / acct.peak_equity


def buy_budget(settings: RiskSettings, acct: AccountState, security_id: int) -> Decimal:
    """Money that may still go into one stock: position_size_pct of equity minus what is already held."""
    cap = acct.equity * settings.position_size_pct
    return max(Decimal(0), cap - acct.holding_values.get(security_id, Decimal(0)))


def size_buy(settings: RiskSettings, acct: AccountState, security_id: int, price: Decimal,
             lot_size: int = tw_rules.LOT_SIZE) -> int:
    """Whole board lots that fit both the position-size budget and the available cash (with a cost reserve)."""
    if price <= 0:
        return 0
    money = min(buy_budget(settings, acct, security_id), acct.available_cash)
    lots = (money / (price * lot_size * (1 + BUY_COST_RESERVE))).to_integral_value(rounding=ROUND_FLOOR)
    return int(lots) * lot_size


def check_order(settings: RiskSettings, acct: AccountState, mkt: MarketContext, req: OrderRequest) -> Verdict:
    checks: list = []

    def rule(name: str, ok: bool, note: str = "") -> bool:
        checks.append([name, bool(ok), note])
        return ok

    def refuse(name: str, detail: str) -> Verdict:
        return Verdict(False, name, detail, checks)

    if req.side not in ("BUY", "SELL"):
        return refuse("side", f"unknown side {req.side!r}")
    if not rule("positive_quantity", req.shares > 0, str(req.shares)):
        return refuse("positive_quantity", "quantity must be positive")
    if not rule("price_positive", req.price > 0, str(req.price)):
        return refuse("price_positive", "no valid reference price")

    if req.side == "SELL":
        held = acct.holdings.get(req.security_id, 0)
        if not rule("holding", req.shares <= held, f"held {held}"):
            return refuse("holding", f"selling {req.shares} but only {held} held (no short selling)")
        whole_lots = req.shares % mkt.lot_size == 0 or req.shares == held
        if not rule("board_lot", whole_lots, f"lot {mkt.lot_size}"):
            return refuse("board_lot", "sell whole board lots or the whole holding")
        return Verdict(True, None, "sell allowed (exits are never blocked by the opening limits)", checks)

    # ---------------------------------------------------------------- BUY
    if not rule("safe_mode", not mkt.safe_mode):
        return refuse("safe_mode", "safe mode is on: no new positions")
    dl = daily_loss(acct)
    if not rule("max_daily_loss", dl < settings.max_daily_loss_pct, f"{dl:.4f} vs {settings.max_daily_loss_pct}"):
        return refuse("max_daily_loss", f"today's loss {dl:.2%} reached the limit {settings.max_daily_loss_pct:.2%}")
    dd = drawdown(acct)
    if not rule("max_drawdown", dd < settings.max_drawdown_pct, f"{dd:.4f} vs {settings.max_drawdown_pct}"):
        return refuse("max_drawdown", f"drawdown {dd:.2%} reached the limit {settings.max_drawdown_pct:.2%}")
    if not rule("eligible", req.security_id in mkt.eligible):
        return refuse("eligible", "not in today's tradable universe (restricted, illiquid, quality issue or delisted)")
    if not rule("board_lot", req.shares % mkt.lot_size == 0, f"lot {mkt.lot_size}"):
        return refuse("board_lot", f"buy whole board lots of {mkt.lot_size}")
    names = {s for s, q in acct.holdings.items() if q > 0} | set(acct.pending_buys)
    is_new = req.security_id not in names
    n_after = len(names) + (1 if is_new else 0)
    if not rule("max_positions", n_after <= settings.max_positions, f"{n_after} vs {settings.max_positions}"):
        return refuse("max_positions", f"{len(names)} positions already (limit {settings.max_positions})")
    value = req.price * req.shares
    budget = buy_budget(settings, acct, req.security_id)
    if not rule("position_size", value <= budget, f"{value} vs {budget}"):
        return refuse("position_size", f"order value {value} exceeds the per-stock budget {budget:.0f} "
                                       f"({settings.position_size_pct:.0%} of equity)")
    need = value * (1 + BUY_COST_RESERVE)
    if not rule("cash", need <= acct.available_cash, f"{need:.0f} vs {acct.available_cash}"):
        return refuse("cash", f"needs about {need:.0f} incl. costs, available {acct.available_cash}")
    return Verdict(True, None, "all risk rules passed", checks)


def exit_signal(settings: RiskSettings, avg_cost: Decimal, close: Decimal, highest_close: Decimal) -> str | None:
    """Exit decided on the T close, executed at the T+1 open: STOP, TARGET or TRAIL (checked in that order)."""
    if close <= avg_cost * (1 - settings.stop_loss_pct):
        return "STOP"
    if settings.take_profit_pct is not None and close >= avg_cost * (1 + settings.take_profit_pct):
        return "TARGET"
    if settings.trailing_stop_pct is not None and highest_close > avg_cost and \
            close <= highest_close * (1 - settings.trailing_stop_pct):
        return "TRAIL"
    return None
