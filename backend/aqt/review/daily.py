"""Daily review of one simulated account: why each trade closed today won or lost.

Everything is computed from records and prices known at the review time (the day's close): the entry decision
(score, regime, planned stop / target) against what happened (fill prices, excursions while held, exit reason).
Each closed trade gets error-pattern tags; tags feed the weekly review and its research proposals.
Stored as an append-only `reviews` row (DAILY), one per account per day; failures are never left out."""
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aqt.data.pit import TPE
from aqt.models import ClosedTrade, DailyPrice, Fill, Order, Review, Security, TradeDecision

KIND = "sim_daily_review"
EARLY_DAYS = 2           # an entry that is under water by the stop distance this soon was badly timed
GIVE_BACK = Decimal("0.5")  # a trade that was up at least half the target distance and still closed at a loss
SYSTEM = ("你是台股模擬交易的檢討員。以下是程式算好的今日平倉檢討（每筆交易的進場理由、預期、實際結果與錯誤標籤）。"
          "用繁體中文寫 200 字以內的檢討：今天成敗的主要原因、重複出現的錯誤。只能用資料中的數字，不得新增預測或建議買賣，"
          "要寫明是模擬交易。")
TAGS = {
    "TARGET_HIT": "達到停利",
    "STOPPED": "觸發停損",
    "EARLY_ADVERSE": "進場後很快逆向（進場時機差）",
    "GAVE_BACK": "曾有獲利但回吐成虧損（出場太慢）",
    "SIGNAL_EXIT": "策略訊號出場",
    "WIN": "獲利",
    "LOSS": "虧損",
}


def _day_bounds(d: date):
    start = datetime.combine(d, time(0), tzinfo=TPE)
    return start, start + timedelta(days=1)


def _entry_decision(s: Session, t: ClosedTrade) -> TradeDecision | None:
    ids = t.entry_fill_ids or []
    if not ids:
        return None
    return s.scalar(select(TradeDecision).join(Order, Order.decision_id == TradeDecision.id)
                    .join(Fill, Fill.order_id == Order.id).where(Fill.id == ids[0]))


def _avg_price(s: Session, fill_ids: list) -> Decimal | None:
    fills = s.scalars(select(Fill).where(Fill.id.in_(fill_ids or [0]))).all()
    q = sum(f.quantity for f in fills)
    return (sum(Decimal(f.fill_price) * f.quantity for f in fills) / q) if q else None


def analyse_trade(s: Session, t: ClosedTrade, d: date) -> dict:
    dec = _entry_decision(s, t)
    entry = _avg_price(s, t.entry_fill_ids)
    exitp = _avg_price(s, t.exit_fill_ids)
    bars = s.execute(select(DailyPrice.trade_date, DailyPrice.high, DailyPrice.low, DailyPrice.close)
                     .where(DailyPrice.security_id == t.security_id,
                            DailyPrice.trade_date >= t.entry_time.astimezone(TPE).date(),
                            DailyPrice.trade_date <= min(t.exit_time.astimezone(TPE).date(), d))
                     .order_by(DailyPrice.trade_date)).all()
    mfe = mae = early = None
    if entry and bars:
        highs = [Decimal(b.high) for b in bars if b.high is not None]
        lows = [Decimal(b.low) for b in bars if b.low is not None]
        mfe = float(max(highs) / entry - 1) if highs else None
        mae = float(min(lows) / entry - 1) if lows else None
        e_lows = [Decimal(b.low) for b in bars[:EARLY_DAYS] if b.low is not None]
        early = float(min(e_lows) / entry - 1) if e_lows else None
    stop = Decimal(dec.planned_stop) if dec and dec.planned_stop is not None else None
    target = Decimal(dec.planned_target) if dec and dec.planned_target is not None else None
    stop_dist = float(1 - stop / entry) if stop and entry else None
    tgt_dist = float(target / entry - 1) if target and entry else None
    pnl = Decimal(t.net_pnl)
    tags = ["WIN" if pnl > 0 else "LOSS"]
    tags.append({"TARGET": "TARGET_HIT", "STOP": "STOPPED", "SIGNAL": "SIGNAL_EXIT"}.get(t.exit_reason, t.exit_reason))
    if early is not None and stop_dist and -early >= stop_dist:
        tags.append("EARLY_ADVERSE")
    if pnl <= 0 and mfe is not None and tgt_dist and mfe >= float(GIVE_BACK) * tgt_dist:
        tags.append("GAVE_BACK")
    code = s.scalar(select(Security.code).where(Security.id == t.security_id))
    return {"closed_trade_id": t.id, "code": code, "security_id": t.security_id, "quantity": t.quantity,
            "entry_time": t.entry_time, "exit_time": t.exit_time, "holding_days": t.holding_days,
            "entry_price": None if entry is None else float(entry), "exit_price": None if exitp is None else float(exitp),
            "net_pnl": float(pnl), "return_pct": float(t.return_pct), "total_costs": float(t.total_costs),
            "exit_reason": t.exit_reason,
            "expected": {"score": dec.score if dec else None, "regime": dec.market_regime if dec else None,
                         "reasoning": dec.reasoning if dec else None,
                         "planned_stop": None if stop is None else float(stop),
                         "planned_target": None if target is None else float(target)},
            "actual": {"max_favourable": mfe, "max_adverse": mae, "early_adverse": early},
            "tags": tags}


def _text(account_id: int, d: date, trades: list[dict], counts: dict, why: str | None) -> str:
    head = f"**模擬帳戶 {account_id}，{d} 每日檢討**（模擬，非真實交易）\n\n"
    if not trades:
        return head + "今天沒有平倉交易。" + (f"\n\n今日決策：{json.dumps(counts, ensure_ascii=False)}" if counts else "")
    lines = []
    for x in trades:
        tag = "、".join(TAGS.get(t, t) for t in x["tags"])
        lines.append(f"- {x['code']}：淨損益 {x['net_pnl']:,.0f}（{x['return_pct']:.2%}，持有 {x['holding_days']} 天，"
                     f"成本 {x['total_costs']:,.0f}）；{tag}。")
    wins = sum(1 for x in trades if x["net_pnl"] > 0)
    tail = f"\n\n今日平倉 {len(trades)} 筆，獲利 {wins} 筆、虧損 {len(trades) - wins} 筆（全部列出，含虧損）。"
    return head + "\n".join(lines) + tail + (f"\n\n_檢討文字由程式產生：{why}_" if why else "")


def review_day(s: Session, account_id: int, d: date, client=None, now: datetime | None = None) -> dict:
    from aqt.ai.summary import narrate
    title = f"sim account {account_id} review {d}"
    old = s.scalar(select(Review).where(Review.period_type == "DAILY", Review.title == title))
    if old is not None:
        return {"review_id": old.id, "created": False}
    a, b = _day_bounds(d)
    closed = s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == account_id, ClosedTrade.exit_time >= a,
                                                 ClosedTrade.exit_time < b).order_by(ClosedTrade.id)).all()
    trades = [analyse_trade(s, t, d) for t in closed]
    counts: dict[str, int] = {}
    for act, ok in s.execute(select(TradeDecision.action, TradeDecision.approved).where(
            TradeDecision.account_id == account_id, TradeDecision.data_cutoff_at >= a, TradeDecision.data_cutoff_at < b)):
        k = act if ok else f"{act}_REFUSED"
        counts[k] = counts.get(k, 0) + 1
    findings = {"kind": KIND, "account_id": account_id, "trades": trades, "decision_counts": counts,
                "tag_counts": {t: sum(t in x["tags"] for x in trades) for t in TAGS if any(t in x["tags"] for x in trades)}}
    prompt = json.dumps(findings, ensure_ascii=False, default=str, sort_keys=True)
    n = narrate(s, KIND, SYSTEM, prompt, client=client, now=now, skip_reason=None if trades else "no closed trades")
    body = _text(account_id, d, trades, counts, None if n["source"] == "CLAUDE" else n["why"])
    if n["source"] == "CLAUDE":
        body += f"\n\n**Claude 檢討**（{n['model']}，根據上面程式算出的數字）\n\n{n['text']}"
    findings.update(source=n["source"], fallback_reason=n["why"], prompt_sha256=n["sha"])
    r = Review(period_type="DAILY", period_start=d, period_end=d, title=title, content_md=body,
               findings=json.loads(json.dumps(findings, default=str)), llm_call_id=n["llm_call_id"])
    s.add(r)
    s.flush()
    return {"review_id": r.id, "created": True, "closed_trades": len(trades), "source": n["source"]}
