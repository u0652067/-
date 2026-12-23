"""PHASE 5: endpoints the website needs beyond the read-only data API.

Writes are limited to the user's own SIMULATION controls (open an account, change its risk settings, pause /
resume it). They need the `AQT_API_WRITE_TOKEN` bearer token; with no token configured every write is refused.
Nothing here can place a real order, reach a broker, or change a decision, a fill or any audited record."""
import hmac
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aqt.config import get_settings
from aqt.data.pit import TPE

router = APIRouter()
NO_DATA = "尚無資料"
SIM = "SIMULATION ONLY. 模擬交易，非真實投資成績。"


def _db():
    from aqt.api.main import db  # the same dependency the rest of the API (and the tests) override
    yield from db()


def require_writer(authorization: str | None = Header(default=None)) -> None:
    token = get_settings().api_write_token
    if not token:
        raise HTTPException(403, "writes are disabled: AQT_API_WRITE_TOKEN is not configured")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(401, "missing or wrong write token")


def _account(s: Session, account_id: int):
    from aqt.models import SimAccount
    a = s.get(SimAccount, account_id)
    if a is None:
        raise HTTPException(404, f"unknown simulated account {account_id}")
    return a


def _settings_out(s: Session, account_id: int) -> dict:
    from aqt.models import AccountSettings
    from aqt.sim.settings import from_row
    row = s.get(AccountSettings, account_id)
    return from_row(row).to_dict() if row else {}


# ------------------------------------------------------------------ settings
class SettingsIn(BaseModel):
    risk_level: str = "BALANCED"
    position_size_pct: str | None = None
    max_positions: int | None = None
    max_daily_loss_pct: str | None = None
    max_drawdown_pct: str | None = None
    stop_loss_pct: str | None = None
    take_profit_pct: str | None = None
    trailing_stop_pct: str | None = None


def _resolve(body: SettingsIn):
    from aqt.sim.settings import resolve
    given = body.model_dump(exclude_unset=True)
    level = given.pop("risk_level", "BALANCED")
    try:
        return resolve(level, **given)
    except (ValueError, InvalidOperation) as e:
        raise HTTPException(422, str(e)) from None


@router.get("/api/sim/accounts/{account_id}/settings")
def get_settings_(account_id: int, s: Session = Depends(_db)):
    from aqt.models import AccountSettingsHistory
    _account(s, account_id)
    hist = s.scalars(select(AccountSettingsHistory).where(AccountSettingsHistory.account_id == account_id)
                     .order_by(AccountSettingsHistory.id.desc())).all()
    from aqt.sim.settings import PRESETS
    return {"note": SIM, "current": _settings_out(s, account_id),
            "presets": {k: v.to_dict() for k, v in PRESETS.items()},
            "history": [dict(at=h.created_at, settings=h.settings, changed_by=h.changed_by) for h in hist]}


@router.put("/api/sim/accounts/{account_id}/settings", dependencies=[Depends(require_writer)])
def put_settings(account_id: int, body: SettingsIn, s: Session = Depends(_db)):
    from aqt.sim.settings import save
    _account(s, account_id)
    save(s, account_id, _resolve(body), changed_by="web")
    return {"note": SIM, "current": _settings_out(s, account_id)}


# ------------------------------------------------------------------ open / pause / resume
class OpenIn(SettingsIn):
    name: str = Field(min_length=1, max_length=100)
    capital: str


@router.post("/api/sim/accounts", status_code=201, dependencies=[Depends(require_writer)])
def open_account(body: OpenIn, s: Session = Depends(_db)):
    """Opens a SIMULATION account trading the score strategy; it trades only once a version of it has passed
    walk-forward review (until then it records a daily SKIP). There is no way to open anything else."""
    from aqt.sim import daily, ledger
    try:
        capital = Decimal(body.capital)
    except InvalidOperation:
        raise HTTPException(422, "capital must be a number") from None
    if not capital.is_finite() or capital <= 0 or capital > Decimal("1e12"):
        raise HTTPException(422, "capital must be positive")
    settings = _resolve(SettingsIn(**body.model_dump(exclude_unset=True, exclude={"name", "capital"})))
    start = datetime.now(TPE).date()
    aid = ledger.open_account(s, body.name, capital, settings, datetime.combine(start, time(9), tzinfo=TPE))
    daily.set_plan(s, aid, daily.AccountPlan("OFFICIAL", "score_rank_v1", {}, None))
    return {"note": SIM, "account_id": aid, "mode": "SIMULATION", "purpose": "OFFICIAL"}


def _set_status(s: Session, account_id: int, status: str) -> dict:
    a = _account(s, account_id)
    a.status = status
    s.flush()
    return {"note": SIM, "account_id": a.id, "status": a.status}


@router.post("/api/sim/accounts/{account_id}/pause", dependencies=[Depends(require_writer)])
def pause(account_id: int, s: Session = Depends(_db)):
    return _set_status(s, account_id, "STOPPED")


@router.post("/api/sim/accounts/{account_id}/resume", dependencies=[Depends(require_writer)])
def resume(account_id: int, s: Session = Depends(_db)):
    return _set_status(s, account_id, "RUNNING")


# ------------------------------------------------------------------ dashboard / strategies / research
@router.get("/api/dashboard")
def dashboard(s: Session = Depends(_db)):
    from aqt.models import DailyPrice, MarketRegime, SystemState
    from aqt.sim.report import performance, status
    accounts = status(s)
    for a in accounts:
        a["performance"] = performance(s, a["account_id"])
    safe = s.get(SystemState, "safe_mode")
    reg = s.scalar(select(MarketRegime).order_by(MarketRegime.regime_date.desc()).limit(1))
    return {"note": SIM, "safe_mode": bool(safe and (safe.value or {}).get("on")),
            "safe_mode_reason": (safe.value or {}).get("reason") if safe else None,
            "latest_trade_date": s.scalar(select(func.max(DailyPrice.trade_date))),
            "market_regime": None if reg is None else dict(date=reg.regime_date, regime=reg.regime,
                                                           trend_score=reg.trend_score, volatility=reg.volatility,
                                                           breadth=reg.breadth, detail=reg.detail),
            "accounts": accounts, "empty_text": NO_DATA}


@router.get("/api/strategies")
def strategies(s: Session = Depends(_db)):
    from aqt.models import BacktestRun, Strategy, StrategyStageChange, StrategyVersion
    out = []
    for st in s.scalars(select(Strategy).order_by(Strategy.id)):
        versions = []
        for v in s.scalars(select(StrategyVersion).where(StrategyVersion.strategy_id == st.id)
                           .order_by(StrategyVersion.id)):
            changes = s.scalars(select(StrategyStageChange).where(StrategyStageChange.strategy_version_id == v.id)
                                .order_by(StrategyStageChange.id)).all()
            runs = s.scalars(select(BacktestRun).where(BacktestRun.strategy_version_id == v.id)
                             .order_by(BacktestRun.id.desc()).limit(20)).all()
            versions.append(dict(id=v.id, version=v.version, stage=v.stage, params=v.params,
                                 change_reason=v.change_reason, created_at=v.created_at,
                                 stage_changes=[dict(at=c.created_at, from_stage=c.from_stage, to_stage=c.to_stage,
                                                     reason=c.reason) for c in changes],
                                 backtests=[dict(id=r.id, kind=r.kind, start=r.period_start, end=r.period_end,
                                                 metrics=r.metrics) for r in runs]))
        out.append(dict(id=st.id, code=st.code, name=st.name, horizon=st.horizon, description=st.description,
                        versions=versions))
    return {"note": "回測與模擬結果都不是真實投資成績。", "data": out}


@router.get("/api/research")
def research(limit: int = Query(50, le=500), s: Session = Depends(_db)):
    from aqt.models import FactorStudy, ResearchProposal, Review
    reviews = s.scalars(select(Review).order_by(Review.period_end.desc(), Review.id.desc()).limit(limit)).all()
    props = s.scalars(select(ResearchProposal).order_by(ResearchProposal.id.desc()).limit(limit)).all()
    studies = s.scalars(select(FactorStudy).order_by(FactorStudy.id.desc()).limit(limit)).all()
    return {"note": "研究紀錄；分數與因子結果不是獲利機率。",
            "reviews": [dict(id=r.id, period=r.period_type, start=r.period_start, end=r.period_end, title=r.title,
                             content_md=r.content_md, source=(r.findings or {}).get("source")) for r in reviews],
            "proposals": _proposals_with_versions(s, props),
            "factor_studies": [dict(id=f.id, group=f.study_group, factor=f.factor, horizon=f.horizon_days,
                                    start=f.period_start, end=f.period_end, result=f.result) for f in studies]}


def _gate(c) -> dict:
    """One stage-log entry for the page: the gate, whether it moved the version, and the overfitting numbers."""
    ev = c.evidence or {}
    out = dict(at=c.created_at, from_stage=c.from_stage, to_stage=c.to_stage, reason=c.reason)
    if "deflated_sharpe" in ev:
        out["overfitting"] = {"dsr": (ev.get("deflated_sharpe") or {}).get("dsr"),
                              "trials": (ev.get("deflated_sharpe") or {}).get("trials"),
                              "stable_share": ev.get("stable_share"), "rule": ev.get("rule")}
    if ev.get("gate_failures"):
        out["failures"] = ev["gate_failures"]
    return out


def _proposals_with_versions(s: Session, props) -> list[dict]:
    """Each research proposal with the versions tested for it (their own proposal rows share its weakness and
    hypothesis) and every stage-log entry of those versions, passed or not."""
    from aqt.models import ResearchProposal, StrategyStageChange, StrategyVersion
    origins = [p for p in props if p.candidate_version_id is None]
    keys = {(p.weakness, p.hypothesis) for p in origins}
    out = []
    for p in props:
        if p.candidate_version_id is not None and (p.weakness, p.hypothesis) in keys:
            continue                                   # shown under its origin proposal
        kids = [p] if p.candidate_version_id is not None else s.scalars(
            select(ResearchProposal).where(ResearchProposal.weakness == p.weakness,
                                           ResearchProposal.hypothesis == p.hypothesis,
                                           ResearchProposal.candidate_version_id.is_not(None))
            .order_by(ResearchProposal.id)).all()
        versions = []
        for k in kids:
            v = s.get(StrategyVersion, k.candidate_version_id)
            log = s.scalars(select(StrategyStageChange).where(StrategyStageChange.strategy_version_id == v.id)
                            .order_by(StrategyStageChange.id)).all()
            versions.append(dict(id=v.id, version=v.version, stage=v.stage, params=v.params, status=k.status,
                                 conclusion=k.conclusion, gates=[_gate(c) for c in log]))
        out.append(dict(id=p.id, weakness=p.weakness, hypothesis=p.hypothesis, plan=p.plan, status=p.status,
                        conclusion=p.conclusion, created_at=p.created_at, versions=versions))
    return out
