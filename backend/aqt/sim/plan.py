"""The plan of a simulated account (system_state `sim_account:<id>`): purpose, strategy, parameters and, for an
OFFICIAL account, the strategy version it may trade. Kept apart from aqt.sim.daily so that writing a plan (the web
API) never imports the trading or research engine."""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from aqt.models import SystemState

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
