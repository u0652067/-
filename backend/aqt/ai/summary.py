"""Daily decision summary of one simulated account, in Traditional Chinese.

The decisions (and their reasons) were already written by the trading code; Claude only rewrites them as a
short readable note. Every call is recorded in llm_calls, and a daily dollar budget is checked before any call.
Without an API key, over budget, or on any API failure, a fixed-format summary built by code is stored
instead, so a report always exists and the reason it is not Claude's is recorded.

Stored as an append-only `reviews` row (period DAILY); one per account per day."""
import hashlib
import json
import logging
import time as _time
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aqt.config import get_settings
from aqt.data.pit import TPE
from aqt.models import LlmCall, Review, Security, TradeDecision

log = logging.getLogger("aqt")
PURPOSE = "daily_decision_summary"
MAX_TOKENS = 2000
# USD per 1M tokens (input, output), first-party list prices, 2026-12. Unknown model -> the highest listed.
PRICES = {"claude-opus-5-6": (4.0, 20.0), "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-6": (2.0, 10.0),
          "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0)}
SYSTEM = (
    "你是台股模擬交易系統的報告撰寫者。以下是程式今天已經做出的模擬交易決策與原因，"
    "請用繁體中文寫一段 150 字以內的摘要給使用者看：今天做了什麼、為什麼、有哪些被風控擋下或跳過。"
    "只能根據提供的資料，不得新增預測、目標價或任何資料中沒有的數字；不得給投資建議；"
    "要清楚寫出這是模擬交易，不是真實下單。")


def _price(model: str) -> tuple[float, float]:
    return PRICES.get(model, max(PRICES.values()))


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pi, po = _price(model)
    return round((input_tokens * pi + output_tokens * po) / 1_000_000, 6)


def spent_today(session: Session, today: date) -> float:
    start = datetime.combine(today, time(0), tzinfo=TPE)
    return float(session.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(
        LlmCall.created_at >= start, LlmCall.created_at < start + timedelta(days=1))) or 0.0)


def _title(account_id: int, d: date) -> str:
    return f"sim account {account_id} decisions {d}"


def decisions_of(session: Session, account_id: int, d: date) -> list[dict]:
    start = datetime.combine(d, time(0), tzinfo=TPE)
    rows = session.execute(
        select(TradeDecision, Security.code).outerjoin(Security, Security.id == TradeDecision.security_id)
        .where(TradeDecision.account_id == account_id, TradeDecision.data_cutoff_at >= start,
               TradeDecision.data_cutoff_at < start + timedelta(days=1)).order_by(TradeDecision.id)).all()
    return [{"id": t.id, "code": code, "action": t.action, "approved": t.approved, "score": t.score,
             "regime": t.market_regime, "reasoning": t.reasoning,
             "risk_verdict": (t.risk_check or {}).get("verdict")}
            for t, code in rows]


def fallback_text(account_id: int, d: date, decisions: list[dict], why: str) -> str:
    """Code-built summary: the same facts, no wording by a model."""
    if not decisions:
        body = "今天沒有任何決策紀錄。"
    else:
        lines = []
        for x in decisions:
            ok = "通過" if x["approved"] else "未通過"
            lines.append(f"- {x['action']} {x['code'] or '（全帳戶）'}（風控{ok}）：{x['reasoning']}")
        body = "\n".join(lines)
    return f"**模擬交易帳戶 {account_id}，{d} 決策紀錄**（模擬，非真實下單）\n\n{body}\n\n_摘要由程式產生：{why}_"


def _call_claude(client, model: str, prompt: str, system: str = SYSTEM):
    """One short Messages request. Returns (text, input_tokens, output_tokens, stop_reason)."""
    resp = client.beta.messages.create(
        model=model, max_tokens=MAX_TOKENS, system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    return text, resp.usage.input_tokens, resp.usage.output_tokens, resp.stop_reason


def narrate(session: Session, purpose: str, system: str, prompt: str, client=None, now: datetime | None = None,
            skip_reason: str | None = None) -> dict:
    """One budgeted, recorded Claude call that only rewrites facts already computed by code.

    Returns {"source": "CLAUDE"|"FALLBACK", "text", "why", "llm_call_id", "sha", "model"}. Never raises on an
    API failure: the caller then stores its own code-built text, with `why` saying what happened."""
    st = get_settings()
    model = st.llm_model
    sha = hashlib.sha256((system + prompt).encode()).hexdigest()
    today = (now or datetime.now(TPE)).astimezone(TPE).date()
    budget = float(st.llm_daily_budget_usd)
    # worst case: prompt chars as tokens (over-estimate for CJK-heavy JSON is fine) + full max_tokens out
    worst = cost_usd(model, len(system) + len(prompt), MAX_TOKENS)
    out = {"source": "FALLBACK", "text": None, "why": None, "llm_call_id": None, "sha": sha, "model": model}
    if skip_reason:
        out["why"] = skip_reason
    elif client is None and not st.anthropic_api_key:
        out["why"] = "AQT_ANTHROPIC_API_KEY not set"
    elif spent_today(session, today) + worst > budget:
        out["why"] = f"daily LLM budget USD {budget} would be exceeded"
    else:
        if client is None:
            import anthropic
            client = anthropic.Anthropic(api_key=st.anthropic_api_key, timeout=60.0, max_retries=2)
        t0 = _time.monotonic()
        try:
            text, tin, tout, stop = _call_claude(client, model, prompt, system)
            status = "OK" if stop == "end_turn" and text else ("REFUSED" if stop == "refusal" else "INCOMPLETE")
        except Exception as e:  # noqa: BLE001 - any API/network failure falls back; recorded, never raised
            log.warning("claude %s failed: %s", purpose, type(e).__name__)
            tin = tout = 0
            status, text = "ERROR", None
        call = LlmCall(purpose=purpose, model=model, input_tokens=tin, output_tokens=tout,
                       cost_usd=cost_usd(model, tin, tout), latency_ms=int((_time.monotonic() - t0) * 1000),
                       prompt_sha256=sha, status=status)
        session.add(call)
        session.flush()
        out["llm_call_id"] = call.id
        if status == "OK":
            out.update(source="CLAUDE", text=text)
        else:
            out["why"] = f"Claude call {status}"
    return out


def summarize_day(session: Session, account_id: int, d: date, client=None, now: datetime | None = None) -> dict:
    """Write (once) the daily summary review for one account. `client` is injectable for tests."""
    title = _title(account_id, d)
    existing = session.scalar(select(Review).where(Review.period_type == "DAILY", Review.title == title))
    if existing is not None:
        return {"review_id": existing.id, "source": existing.findings.get("source"), "created": False}
    decisions = decisions_of(session, account_id, d)
    prompt = json.dumps({"account_id": account_id, "date": str(d), "simulation_only": True,
                         "decisions": decisions}, ensure_ascii=False, default=str, sort_keys=True)
    n = narrate(session, PURPOSE, SYSTEM, prompt, client=client, now=now,
                skip_reason=None if decisions else "no decisions")
    source, why, call_id, text, sha, model = n["source"], n["why"], n["llm_call_id"], n["text"], n["sha"], n["model"]
    content = (f"**模擬交易帳戶 {account_id}，{d} 決策摘要**（模擬，非真實下單）\n\n{text}\n\n"
               f"_由 Claude（{model}）根據當日已寫入的決策紀錄撰寫；決策本身由程式產生。_"
               if source == "CLAUDE" else fallback_text(account_id, d, decisions, why))
    r = Review(period_type="DAILY", period_start=d, period_end=d, title=title, content_md=content,
               findings={"account_id": account_id, "source": source, "fallback_reason": why,
                         "decision_ids": [x["id"] for x in decisions], "prompt_sha256": sha},
               llm_call_id=call_id)
    session.add(r)
    session.flush()
    return {"review_id": r.id, "source": source, "fallback_reason": why, "llm_call_id": call_id, "created": True}
