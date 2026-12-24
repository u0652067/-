"""Weekly / monthly review of one simulated account and the research proposals it raises.

Computed from every trade closed in the period (winners and losers), with only prices known at the end of the
period. A pattern that repeats often enough, with a minimum sample, becomes a research proposal
("weakness X, research method Y") in `research_proposals`; it is a question to test, never a change to the
live strategy. One review per account per period; one OPEN proposal per pattern per account."""
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aqt.data.calendar import expected_trading_day
from aqt.data.pit import TPE
from aqt.models import AccountSettings, ClosedTrade, DailyPrice, ResearchProposal, Review
from aqt.review.daily import TAGS, analyse_trade

KIND = "sim_period_review"
WHIPSAW_DAYS = 5   # a stopped trade whose close is back above the entry price within this many trading days
SYSTEM = ("你是台股模擬交易的檢討員。以下是程式算好的本期檢討數字與系統提出的研究提案。用繁體中文寫 300 字以內："
          "本期表現、主要弱點、為什麼要研究這些提案。只能用資料中的數字，不得新增預測或買賣建議，要寫明是模擬交易。")

# pattern -> (minimum sample, threshold, weakness, hypothesis, plan); the share is computed in _patterns()
RULES = {
    "STOP_WHIPSAW": (5, 0.4, "停損後 {days} 個交易日內股價回到進場價以上：{k}/{n} 筆停損（{share:.0%}）",
                     "停損距離太近，被正常波動洗出場",
                     "在同一段資料上回測停損 {stop} 的 1.5 倍、2 倍與依波動度（ATR）設定的停損；只接受樣本外與 Walk-forward 都更好的版本"),
    "EARLY_ADVERSE": (8, 0.4, "進場後 2 天內就逆向達停損距離：{k}/{n} 筆（{share:.0%}）",
                      "追價進場，進場時機差",
                      "回測「等拉回再進場」與「突破後隔日確認」兩種進場變體，比較進場後最大逆向與報酬"),
    "GAVE_BACK": (5, 0.3, "曾有獲利（達停利距離一半以上）卻以虧損出場：{k}/{n} 筆虧損（{share:.0%}）",
                  "缺少保護獲利的出場規則",
                  "回測加入移動停利（自最高收盤回落 3%、5%、8%），比較盈虧比與回撤"),
    "NO_EDGE": (20, 1.0, "本期 {n} 筆已平倉交易的盈虧比 {pf:.2f} 小於 1",
                "目前的評分或選股沒有優勢",
                "重跑評分因子研究（分位報酬、IC、Holm 校正），並依市場環境分組；若沒有顯著效果就不晉級任何版本"),
    "REGIME_LOSS": (8, 0.0, "在 {regime} 環境下 {n} 筆交易合計淨虧損 {pnl:,.0f}",
                    "策略在這種市場環境下不適用",
                    "回測加入市場環境濾網（{regime} 時不開新倉），比較全期間與各環境的報酬與回撤"),
}


def _bounds(start: date, end: date):
    return datetime.combine(start, time(0), tzinfo=TPE), datetime.combine(end + timedelta(days=1), time(0), tzinfo=TPE)


def _whipsaw(s: Session, x: dict, until: date) -> bool | None:
    """None when the period ended before WHIPSAW_DAYS trading days after the exit were known."""
    exit_day = datetime.fromisoformat(str(x["exit_time"])).astimezone(TPE).date()
    closes = s.scalars(select(DailyPrice.close).where(DailyPrice.security_id == x["security_id"],
                                                      DailyPrice.trade_date > exit_day, DailyPrice.trade_date <= until)
                       .order_by(DailyPrice.trade_date).limit(WHIPSAW_DAYS)).all()
    if len(closes) < WHIPSAW_DAYS or not x["entry_price"]:
        return None
    return any(c is not None and float(c) >= x["entry_price"] for c in closes)


def _patterns(s: Session, trades: list[dict], until: date, stop_pct) -> list[tuple[str, dict]]:
    out = []
    stops = [x for x in trades if "STOPPED" in x["tags"]]
    judged = [w for w in (_whipsaw(s, x, until) for x in stops) if w is not None]
    if judged:
        k = sum(judged)
        out.append(("STOP_WHIPSAW", {"k": k, "n": len(judged), "share": k / len(judged), "days": WHIPSAW_DAYS,
                                     "stop": f"{float(stop_pct):.0%}" if stop_pct is not None else "目前設定"}))
    k = sum("EARLY_ADVERSE" in x["tags"] for x in trades)
    out.append(("EARLY_ADVERSE", {"k": k, "n": len(trades), "share": k / len(trades) if trades else 0}))
    losses = [x for x in trades if x["net_pnl"] <= 0]
    k = sum("GAVE_BACK" in x["tags"] for x in losses)
    out.append(("GAVE_BACK", {"k": k, "n": len(losses), "share": k / len(losses) if losses else 0}))
    gw = sum(x["net_pnl"] for x in trades if x["net_pnl"] > 0)
    gl = -sum(x["net_pnl"] for x in trades if x["net_pnl"] <= 0)
    pf = gw / gl if gl > 0 else None
    out.append(("NO_EDGE", {"n": len(trades), "pf": pf if pf is not None else 99.0, "share": 1 - (pf or 99.0)}))
    by: dict[str, list] = {}
    for x in trades:
        by.setdefault(x["expected"]["regime"] or "UNKNOWN", []).append(x["net_pnl"])
    for regime, p in sorted(by.items()):
        out.append(("REGIME_LOSS", {"regime": regime, "n": len(p), "pnl": sum(p), "share": -sum(p)}))
    return out


def _stats(trades: list[dict]) -> dict:
    n = len(trades)
    wins = [x["net_pnl"] for x in trades if x["net_pnl"] > 0]
    losses = [x["net_pnl"] for x in trades if x["net_pnl"] <= 0]
    gl = -sum(losses)
    return {"closed_trades": n, "wins": len(wins), "losses": len(losses), "win_rate": len(wins) / n if n else None,
            "net_pnl": sum(x["net_pnl"] for x in trades), "costs": sum(x["total_costs"] for x in trades),
            "profit_factor": sum(wins) / gl if gl > 0 else None,
            "by_exit_reason": {r: sum(1 for x in trades if x["exit_reason"] == r) for r in sorted({x["exit_reason"] for x in trades})},
            "tag_counts": {t: sum(t in x["tags"] for x in trades) for t in TAGS if any(t in x["tags"] for x in trades)}}


def _pf(v) -> str:
    return "—" if v is None else f"{v:.2f}"


def review_period(s: Session, account_id: int, period: str, start: date, end: date, client=None,
                  now: datetime | None = None) -> dict:
    from aqt.ai.summary import narrate
    assert period in ("WEEKLY", "MONTHLY")
    title = f"sim account {account_id} {period.lower()} {start}..{end}"
    old = s.scalar(select(Review).where(Review.period_type == period, Review.title == title))
    if old is not None:
        return {"review_id": old.id, "created": False}
    a, b = _bounds(start, end)
    closed = s.scalars(select(ClosedTrade).where(ClosedTrade.account_id == account_id, ClosedTrade.exit_time >= a,
                                                 ClosedTrade.exit_time < b).order_by(ClosedTrade.id)).all()
    trades = [analyse_trade(s, t, end) for t in closed]
    st = s.get(AccountSettings, account_id)
    stats = _stats(trades)
    raised = []
    for key, f in _patterns(s, trades, end, st.stop_loss_pct if st else None):
        min_n, thr, weak, hyp, plan = RULES[key]
        if f["n"] < min_n or f["share"] < thr or (key == "REGIME_LOSS" and f["pnl"] >= 0):
            continue
        raised.append({"pattern": key, "weakness": f"[{key}] " + weak.format(**f), "hypothesis": hyp,
                       "plan": plan.format(**f), "facts": f})
    findings = {"kind": KIND, "account_id": account_id, "period": period, "start": str(start), "end": str(end),
                "stats": stats, "proposals": raised, "trade_ids": [x["closed_trade_id"] for x in trades]}
    prompt = json.dumps(findings, ensure_ascii=False, default=str, sort_keys=True)
    n = narrate(s, KIND, SYSTEM, prompt, client=client, now=now, skip_reason=None if trades else "no closed trades")
    label = "每週" if period == "WEEKLY" else "每月"
    lines = [f"**模擬帳戶 {account_id}，{start}～{end} {label}檢討**（模擬，非真實交易）", ""]
    if not trades:
        lines.append("本期沒有平倉交易。")
    else:
        lines.append(f"平倉 {stats['closed_trades']} 筆（獲利 {stats['wins']}、虧損 {stats['losses']}，全部計入），"
                     f"淨損益 {stats['net_pnl']:,.0f}，交易成本 {stats['costs']:,.0f}，"
                     f"盈虧比 {_pf(stats['profit_factor'])}。")
        lines.append("錯誤標籤：" + ("、".join(f"{TAGS.get(k, k)} {v}" for k, v in stats["tag_counts"].items()) or "無"))
    for p in raised:
        lines.append(f"- 研究提案：{p['weakness']}。假說：{p['hypothesis']}。方法：{p['plan']}。")
    if n["source"] == "CLAUDE":
        lines += ["", f"**Claude 檢討**（{n['model']}，根據上面程式算出的數字）", "", n["text"]]
    else:
        lines += ["", f"_檢討文字由程式產生：{n['why']}_"]
    r = Review(period_type=period, period_start=start, period_end=end, title=title, content_md="\n".join(lines),
               findings=json.loads(json.dumps({**findings, "source": n["source"], "fallback_reason": n["why"],
                                                "prompt_sha256": n["sha"]}, default=str)),
               llm_call_id=n["llm_call_id"])
    s.add(r)
    s.flush()
    created = []
    for p in raised:
        tag = f"[{p['pattern']}]"
        dup = s.scalar(select(ResearchProposal).join(Review, Review.id == ResearchProposal.origin_review_id)
                       .where(ResearchProposal.status.in_(("OPEN", "TESTING")), ResearchProposal.weakness.like(f"{tag}%"),
                              Review.title.like(f"sim account {account_id} %")).limit(1))
        if dup is not None:
            continue
        rp = ResearchProposal(origin_review_id=r.id, weakness=p["weakness"], hypothesis=p["hypothesis"], plan=p["plan"])
        s.add(rp)
        s.flush()
        created.append(rp.id)
    return {"review_id": r.id, "created": True, "proposals": created, "source": n["source"]}


def period_ends(s: Session, d: date) -> list[tuple[str, date, date]]:
    """The periods that end on trading day d: the week (Mon..Sun) and / or the month, when d is their last
    trading day (the next trading day falls in another week / month)."""
    nxt = d + timedelta(days=1)
    for _ in range(15):
        if expected_trading_day(s, nxt):
            break
        nxt += timedelta(days=1)
    out = []
    if nxt.isocalendar()[:2] != d.isocalendar()[:2]:
        monday = d - timedelta(days=d.weekday())
        out.append(("WEEKLY", monday, monday + timedelta(days=6)))
    if (nxt.year, nxt.month) != (d.year, d.month):
        first = d.replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        out.append(("MONTHLY", first, last))
    return out
