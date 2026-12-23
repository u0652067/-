"""User risk settings of a simulated account. Every setting must change behaviour (tests prove it).

`risk_level` picks a preset; individual fields given by the user override the preset. Every change is
appended to account_settings_history; a decision records the exact settings it used."""
from dataclasses import asdict, dataclass, fields, replace
from decimal import Decimal

from sqlalchemy.orm import Session

RISK_LEVELS = ("CONSERVATIVE", "BALANCED", "AGGRESSIVE")


@dataclass(frozen=True)
class RiskSettings:
    risk_level: str = "BALANCED"
    position_size_pct: Decimal = Decimal("0.10")   # at most this share of total equity in one stock
    max_positions: int = 8
    max_daily_loss_pct: Decimal = Decimal("0.02")  # today's loss vs yesterday's equity: no new buys beyond it
    max_drawdown_pct: Decimal = Decimal("0.15")    # drawdown from the equity peak: no new buys beyond it
    stop_loss_pct: Decimal = Decimal("0.07")       # close <= cost * (1 - x) -> sell at the next open
    take_profit_pct: Decimal | None = Decimal("0.20")   # close >= cost * (1 + x) -> sell at the next open
    trailing_stop_pct: Decimal | None = None       # close <= highest close since entry * (1 - x) -> sell
    allow_day_trade: bool = False                  # kept False: the daily rhythm cannot day-trade

    def __post_init__(self):
        if self.risk_level not in RISK_LEVELS:
            raise ValueError(f"risk_level must be one of {RISK_LEVELS}")
        for name in ("position_size_pct", "max_daily_loss_pct", "max_drawdown_pct", "stop_loss_pct"):
            v = getattr(self, name)
            if not (Decimal("0") < v <= Decimal("1")):
                raise ValueError(f"{name} must be in (0, 1], got {v}")
        for name in ("take_profit_pct", "trailing_stop_pct"):
            v = getattr(self, name)
            if v is not None and not (Decimal("0") < v <= Decimal("10")):
                raise ValueError(f"{name} must be positive, got {v}")
        if self.max_positions < 1:
            raise ValueError("max_positions must be at least 1")
        if self.allow_day_trade:
            raise ValueError("day trading is not supported by the end-of-day simulation")

    def to_dict(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(self).items()}


PRESETS: dict[str, RiskSettings] = {
    "CONSERVATIVE": RiskSettings("CONSERVATIVE", Decimal("0.05"), 5, Decimal("0.01"), Decimal("0.08"),
                                 Decimal("0.05"), Decimal("0.12"), Decimal("0.08")),
    "BALANCED": RiskSettings(),
    "AGGRESSIVE": RiskSettings("AGGRESSIVE", Decimal("0.20"), 10, Decimal("0.04"), Decimal("0.25"),
                               Decimal("0.10"), Decimal("0.35"), None),
}


def resolve(risk_level: str = "BALANCED", **overrides) -> RiskSettings:
    """Preset of the risk level, then the user's explicit values on top."""
    if risk_level not in PRESETS:
        raise ValueError(f"risk_level must be one of {RISK_LEVELS}")
    known = {f.name for f in fields(RiskSettings)}
    unknown = set(overrides) - known
    if unknown:
        raise ValueError(f"unknown settings: {sorted(unknown)}")
    conv = {k: (Decimal(str(v)) if isinstance(v, (int, float, str)) and k.endswith("_pct") else v)
            for k, v in overrides.items() if v is not None or k in ("take_profit_pct", "trailing_stop_pct")}
    return replace(PRESETS[risk_level], **conv)


def from_row(row) -> RiskSettings:
    return RiskSettings(row.risk_level, Decimal(row.position_size_pct), int(row.max_positions),
                        Decimal(row.max_daily_loss_pct), Decimal(row.max_drawdown_pct), Decimal(row.stop_loss_pct),
                        None if row.take_profit_pct is None else Decimal(row.take_profit_pct),
                        None if row.trailing_stop_pct is None else Decimal(row.trailing_stop_pct),
                        bool(row.allow_day_trade))


def save(session: Session, account_id: int, settings: RiskSettings, changed_by: str = "user") -> RiskSettings:
    """Write the current settings and append the change to the history (the history is never rewritten)."""
    from aqt.models import AccountSettings, AccountSettingsHistory
    row = session.get(AccountSettings, account_id)
    if row is None:
        row = AccountSettings(account_id=account_id)
        session.add(row)
    for k, v in asdict(settings).items():
        setattr(row, k, v)
    session.add(AccountSettingsHistory(account_id=account_id, settings=settings.to_dict(), changed_by=changed_by))
    session.flush()
    return settings
