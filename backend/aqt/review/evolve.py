"""Strategy evolution: a research proposal becomes candidate versions that go through every gate.

proposal -> new immutable versions (one per variant, registered before any run) -> in-sample backtest
(BACKTESTED gate) -> out-of-sample test (OOS_REVIEWED gate) -> overfitting checks -> walk-forward
(WF_REVIEWED gate). A version stops at the first gate it fails; every outcome, passed or not, is written to the
append-only stage log. Nothing replaces the version a simulated account uses: an OFFICIAL account only trades a
version an operator assigns after WF_REVIEWED, and the old version is never changed, so it can always be restored.

Overfitting checks (all variants tried for one proposal form one family):
* Deflated Sharpe ratio (Bailey & Lopez de Prado 2014): the probability that the out-of-sample Sharpe is above
  what the best of N trials would reach by luck, given the variance of the trials' Sharpe ratios, the sample
  length, skew and kurtosis.
* Parameter stability: the same in-sample backtest for the neighbours of the variant (each numeric parameter
  moved one step); the share of neighbours that also keep a positive Sharpe.
"""
import json
import math
from dataclasses import replace
from statistics import NormalDist

from sqlalchemy import select
from sqlalchemy.orm import Session

from aqt.models import BacktestRun, ResearchProposal, StrategyStageChange, StrategyVersion
from aqt.research import promotion as pr
from aqt.research.engine import BacktestConfig
from aqt.research.evaluation import out_of_sample, run_and_save, walk_forward
from aqt.research.metrics import _returns
from aqt.research.registry import EvaluationPlan, register_candidate
from aqt.research.splits import chronological_split, trading_days

EULER = 0.5772156649
OVERFIT = {"min_dsr": 0.95, "min_stable_share": 0.5}   # both required before the walk-forward gate
_N = NormalDist()


def deflated_sharpe(returns: list[float], trial_sharpes: list[float]) -> dict:
    """Per-period (not annualised) Sharpe values. Returns the DSR probability and its inputs."""
    t = len(returns)
    if t < 3 or not trial_sharpes:
        return {"dsr": None, "reason": "too few observations or trials"}
    mu = sum(returns) / t
    sd = math.sqrt(sum((r - mu) ** 2 for r in returns) / (t - 1))
    if sd == 0:
        return {"dsr": None, "reason": "no variation in returns"}
    sr = mu / sd
    m3 = sum((r - mu) ** 3 for r in returns) / t
    m4 = sum((r - mu) ** 4 for r in returns) / t
    var_pop = sum((r - mu) ** 2 for r in returns) / t
    skew = m3 / var_pop ** 1.5 if var_pop > 0 else 0.0
    kurt = m4 / var_pop ** 2 if var_pop > 0 else 3.0
    n = max(len(trial_sharpes), 1)
    tm = sum(trial_sharpes) / n
    v = sum((x - tm) ** 2 for x in trial_sharpes) / (n - 1) if n > 1 else 0.0
    sr0 = 0.0 if n == 1 else math.sqrt(v) * ((1 - EULER) * _N.inv_cdf(1 - 1 / n) + EULER * _N.inv_cdf(1 - 1 / (n * math.e)))
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr ** 2
    if denom <= 0:
        return {"dsr": None, "reason": "non-positive variance term"}
    z = (sr - sr0) * math.sqrt(t - 1) / math.sqrt(denom)
    return {"dsr": _N.cdf(z), "sharpe_per_period": sr, "sr0_expected_max": sr0, "trials": n, "observations": t,
            "skew": skew, "kurtosis": kurt}


def neighbours(params: dict, steps: dict[str, list]) -> list[dict]:
    """Each parameter that has a step list moved to its adjacent values, one at a time."""
    out = []
    for k, values in steps.items():
        if k not in params or params[k] not in values:
            continue
        i = values.index(params[k])
        for j in (i - 1, i + 1):
            if 0 <= j < len(values):
                out.append({**params, k: values[j]})
    return out


def _sharpe_pp(run: BacktestRun) -> list[float]:
    return _returns([float(row[1]) for row in (run.equity_curve or [])])  # [date, equity, cash, exposure]


def _stage_note(s: Session, vid: int, reason: str, evidence: dict) -> None:
    v = s.get(StrategyVersion, vid)
    s.add(StrategyStageChange(strategy_version_id=vid, from_stage=v.stage, to_stage=v.stage, reason=reason,
                              evidence=json.loads(json.dumps(evidence, default=str))))
    s.flush()


def _stopped_at(r: dict) -> str:
    for key, name in (("BACKTESTED", "回測"), ("OOS_REVIEWED", "樣本外"), ("overfitting", "過度擬合檢查"),
                      ("WF_REVIEWED", "Walk-forward")):
        if key not in r:
            return f"沒有進到{name}關"
        if not r[key].get("passed"):
            why = "；".join(r[key].get("gate_failures") or r[key].get("evidence_problems") or []) or "未達門檻"
            return f"停在{name}關（{why}）"
    return "通過全部關卡"


def run_cycle(s: Session, proposal_id: int, code: str, variants: list[dict], plan: EvaluationPlan,
              steps: dict[str, list] | None = None, initial_cash: float = 10_000_000.0) -> dict:
    origin = s.get(ResearchProposal, proposal_id)
    if origin is None or origin.status not in ("OPEN", "TESTING"):
        raise ValueError("proposal must exist and be OPEN or TESTING")
    origin.status = "TESTING"
    base = BacktestConfig(__import__("datetime").date.fromisoformat(plan.start),
                          __import__("datetime").date.fromisoformat(plan.end), initial_cash=initial_cash,
                          markets=tuple(plan.markets), universe_cache={})
    days = trading_days(s, base.start, base.end)
    split = chronological_split(days, 0.6, 0.2)
    train = replace(base, start=split["train"][0], end=split["train"][1])
    results, trial_sharpes = [], []
    regs = [register_candidate(s, code, v, origin.hypothesis, origin.weakness, plan) for v in variants]
    for reg in regs:
        child = s.get(ResearchProposal, reg["proposal_id"])
        child.origin_review_id = origin.origin_review_id
    for v, reg in zip(variants, regs):
        vid, r = reg["strategy_version_id"], {"params": v, "strategy_version_id": reg["strategy_version_id"]}
        results.append(r)
        rid, _ = run_and_save(s, code, v, train, "IN_SAMPLE", {"role": "evolution_in_sample", "proposal": proposal_id})
        r["BACKTESTED"] = pr.review(s, vid, "BACKTESTED", rid)
        if not r["BACKTESTED"]["passed"]:
            continue
        oos = out_of_sample(s, code, [v], base, 0.6, 0.2)
        test_run = s.get(BacktestRun, oos["test"]["run_id"])
        trial_sharpes.append((oos["test"]["metrics"].get("sharpe") or 0.0) / math.sqrt(252))
        r["OOS_REVIEWED"] = pr.review(s, vid, "OOS_REVIEWED", test_run.id)
        r["_test_run"] = test_run.id
    for r in results:   # overfitting checks need the whole family, so they run after every OOS test
        if not r.get("OOS_REVIEWED", {}).get("passed"):
            continue
        vid, v = r["strategy_version_id"], r["params"]
        d = deflated_sharpe(_sharpe_pp(s.get(BacktestRun, r.pop("_test_run"))), trial_sharpes)
        nb = neighbours(v, steps or {})
        nb_sharpes = []
        for p in nb:
            _, res = run_and_save(s, code, p, train, "IN_SAMPLE", {"role": "parameter_stability", "of": v})
            nb_sharpes.append(res.metrics.get("sharpe"))
        stable = (sum(1 for x in nb_sharpes if x is not None and x > 0) / len(nb_sharpes)) if nb_sharpes else None
        check = {"deflated_sharpe": d, "neighbours": nb, "neighbour_sharpes": nb_sharpes, "stable_share": stable,
                 "rule": OVERFIT}
        ok = d.get("dsr") is not None and d["dsr"] >= OVERFIT["min_dsr"] and \
            (stable is None or stable >= OVERFIT["min_stable_share"])
        r["overfitting"] = {**check, "passed": ok}
        _stage_note(s, vid, "overfitting check met" if ok else "overfitting check NOT met: stays at current stage",
                    check)
        if not ok:
            continue
        wf = walk_forward(s, code, [v], base, plan.train_days, plan.test_days)
        r["WF_REVIEWED"] = pr.review(s, vid, "WF_REVIEWED", wf["summary_run_id"])
    for r in results:
        r.pop("_test_run", None)
    passed = [r for r in results if r.get("WF_REVIEWED", {}).get("passed")]
    for r, reg in zip(results, regs):   # each version's own proposal row records where it stopped
        child = s.get(ResearchProposal, reg["proposal_id"])
        child.status = "ACCEPTED" if r in passed else "REJECTED"
        child.conclusion = _stopped_at(r)   # the parameters are on the version itself
    origin.status = "ACCEPTED" if passed else "REJECTED"
    origin.conclusion = (
        f"{len(variants)} 個版本中 {len(passed)} 個通過全部關卡（回測、樣本外、過度擬合檢查、Walk-forward）。"
        + (f"通過的版本 id {', '.join(str(r['strategy_version_id']) for r in passed)}，仍需操作者指定給正式模擬帳戶"
           "才會交易；舊版本保留。" if passed else "沒有版本通過，維持現行版本；所有結果（含失敗）已寫入晉級紀錄。"))
    s.flush()
    return {"proposal_id": proposal_id, "status": origin.status, "results": json.loads(json.dumps(results, default=str)),
            "dsr_trials": len(trial_sharpes)}


# ------------------------------------------------------------------ which proposals the backtest can test
STEPS = {"top_n": [3, 5, 10, 15, 20], "lookback": [5, 10, 20, 40, 60],
         "min_score": [0.0, 50.0, 60.0, 70.0, 80.0],
         "stop_loss_pct": [0.05, 0.07, 0.10, 0.14, 0.20], "trailing_stop_pct": [0.05, 0.08, 0.12, 0.16, 0.20]}
UNSUPPORTED = {"REGIME_LOSS": "虧損發生在無法判斷的市場環境（UNKNOWN，指數歷史不足），或提案沒有記下是哪一種環境，"
                              "無法設定濾網",
               "EARLY_ADVERSE": "這個策略沒有可調整的進場條件參數（lookback 或 min_score）"}


def pattern_of(p: ResearchProposal) -> str | None:
    w = p.weakness or ""
    return w[1:w.index("]")] if w.startswith("[") and "]" in w else None


def _wider(values: list, current) -> list:
    return [x for x in values if current is None or x > float(current)][:3]


def variants_for(pattern: str, base: dict, facts: dict | None = None) -> list[dict]:
    """Parameter variants a proposal is tested with (the account's own rules are in base); empty when the
    backtest cannot express the proposal."""
    facts = facts or {}
    if pattern == "NO_EDGE":
        return [{**base, "top_n": n} for n in STEPS["top_n"] if n != base.get("top_n")][:3]
    if pattern == "EARLY_ADVERSE" and "lookback" in base:
        return [{**base, "lookback": n} for n in STEPS["lookback"] if n != base.get("lookback")][:3]
    if pattern == "EARLY_ADVERSE" and "min_score" in base:   # entered too early: require a stronger score
        return [{**base, "min_score": x} for x in STEPS["min_score"] if x > float(base["min_score"] or 0)][:3]
    if pattern == "STOP_WHIPSAW":      # stopped out, then the price recovered: test wider stops
        return [{**base, "stop_loss_pct": x} for x in _wider(STEPS["stop_loss_pct"], base.get("stop_loss_pct"))]
    if pattern == "GAVE_BACK":         # gains given back before the exit: test trailing stops
        cur = base.get("trailing_stop_pct")
        return [{**base, "trailing_stop_pct": x} for x in STEPS["trailing_stop_pct"] if cur is None or x < float(cur)][:3]
    if pattern == "REGIME_LOSS" and facts.get("regime") and facts["regime"] != "UNKNOWN":
        avoid = sorted(set(base.get("avoid_regimes") or []) | {facts["regime"]})
        return [{**base, "avoid_regimes": avoid}]   # no new positions while that regime is in force
    return []


def _facts(s: Session, p: ResearchProposal) -> dict:
    from aqt.models import Review
    rev = s.get(Review, p.origin_review_id) if p.origin_review_id else None
    for x in ((rev.findings or {}).get("proposals") or []) if rev else []:
        if "[" + str(x.get("pattern")) + "] " in (p.weakness or "") and x.get("weakness") == p.weakness:
            return x.get("facts") or {}
    return {}


def evolve_proposal(s: Session, proposal_id: int, code: str, base: dict, plan: EvaluationPlan) -> dict:
    p = s.get(ResearchProposal, proposal_id)
    pat = pattern_of(p)
    vs = variants_for(pat, base, _facts(s, p)) if pat else []
    if not vs:
        why = UNSUPPORTED.get(pat, "這個提案沒有可自動檢驗的參數變體")
        p.conclusion = f"尚未檢驗：{why}。提案維持 OPEN。"
        s.flush()
        return {"proposal_id": proposal_id, "status": p.status, "skipped": why}
    return run_cycle(s, proposal_id, code, vs, plan, STEPS)


def evolve_pending(s: Session, end, years: int = 5, limit: int = 1) -> list[dict]:
    """Scheduled: test the oldest OPEN proposals that the backtest can express, with the strategy and
    parameters of the simulated account whose review raised them. Research records only; no account changes."""
    from datetime import timedelta
    from aqt.models import Review, SystemState
    out = []
    rows = s.scalars(select(ResearchProposal).where(ResearchProposal.status == "OPEN",
                                                    ResearchProposal.candidate_version_id.is_(None),
                                                    ResearchProposal.conclusion.is_(None))
                     .order_by(ResearchProposal.id)).all()
    tested = 0
    for p in rows:
        if tested >= limit:
            break
        rev = s.get(Review, p.origin_review_id) if p.origin_review_id else None
        aid = (rev.findings or {}).get("account_id") if rev else None
        plan_row = s.get(SystemState, f"sim_account:{aid}") if aid else None
        if plan_row is None:
            continue
        acct_plan = plan_row.value or {}
        from aqt.research.strategies import make
        base = {**make(acct_plan["strategy"]).params, **(acct_plan.get("params") or {}), **_account_rules(s, aid)}
        ep = EvaluationPlan(start=str(end - timedelta(days=365 * years)), end=str(end))
        r = evolve_proposal(s, p.id, acct_plan["strategy"], base, ep)
        tested += 0 if r.get("skipped") else 1      # an untestable proposal gets its reason and does not use a slot
        out.append(r)
    return out


def _account_rules(s: Session, account_id: int) -> dict:
    """The simulated account's exit rules, so the backtest of a variant trades like the account does."""
    from aqt.models import AccountSettings
    from aqt.sim.settings import from_row
    row = s.get(AccountSettings, account_id)
    if row is None:
        return {}
    st = from_row(row)
    return {"stop_loss_pct": float(st.stop_loss_pct),
            **({"trailing_stop_pct": float(st.trailing_stop_pct)} if st.trailing_stop_pct is not None else {})}
