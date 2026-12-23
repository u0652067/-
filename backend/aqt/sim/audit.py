"""PHASE 7: integrity of the simulated books, checked from the stored rows alone (read-only).

* hash chains: every row of trade_decisions, order_events, fills and cash_ledger links to the row before it and
  its row_hash recomputes from its own contents (the same formula as the insert trigger, 0002);
* cash: each ledger entry's balance_after is the previous balance plus its amount, and the last balance is the
  initial capital plus all amounts;
* positions: the open quantity of every security equals bought minus sold over all fills;
* fills: each fill's net amount is gross -/+ commission and tax, and its cash entry carries that amount;
Nothing here writes; a failure is returned as a list of problems, never repaired.
"""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aqt.models import CashLedger, Fill, Position, SimAccount

CHAINED = ("trade_decisions", "order_events", "fills", "cash_ledger")
GENESIS = "0" * 64


def verify_chains(session: Session) -> dict:
    out = {}
    for t in CHAINED:  # table names are constants above, never input
        rows = session.execute(text(
            f"SELECT t.id, t.prev_hash, t.row_hash, "
            f"COALESCE(LAG(t.row_hash) OVER (ORDER BY t.id), '{GENESIS}') AS expected_prev, "
            f"encode(sha256(convert_to(t.prev_hash || row_to_json(json_populate_record(NULL::{t}, "
            f"(to_jsonb(t) || jsonb_build_object('row_hash', NULL))::json))::text, 'UTF8')), 'hex') AS recomputed "
            f"FROM {t} t ORDER BY t.id")).all()
        bad = [r.id for r in rows if r.prev_hash != r.expected_prev or r.recomputed != r.row_hash]
        out[t] = {"rows": len(rows), "broken_ids": bad[:20], "ok": not bad}
    return out


def verify_account(session: Session, account_id: int) -> dict:
    problems: list[str] = []
    acct = session.get(SimAccount, account_id)
    entries = session.scalars(select(CashLedger).where(CashLedger.account_id == account_id)
                              .order_by(CashLedger.id)).all()
    bal = Decimal(0)
    for e in entries:
        if Decimal(e.balance_after) != bal + Decimal(e.amount):
            problems.append(f"cash_ledger {e.id}: balance_after {e.balance_after} != {bal} + {e.amount}")
        bal = Decimal(e.balance_after)
    if entries and bal != Decimal(acct.initial_capital) + sum((Decimal(e.amount) for e in entries
                                                               if e.entry_type != "DEPOSIT"), Decimal(0)):
        problems.append(f"cash {bal} != initial capital + every non-deposit entry")

    fills = session.scalars(select(Fill).where(Fill.account_id == account_id).order_by(Fill.id)).all()
    by_fill = {e.fill_id: e for e in entries if e.fill_id is not None}
    held: dict[int, int] = defaultdict(int)
    for f in fills:
        held[f.security_id] += f.quantity if f.side == "BUY" else -f.quantity
        e = by_fill.get(f.id)
        gross, fees = Decimal(f.gross_amount), Decimal(f.commission) + Decimal(f.tax)
        want = -(gross + fees) if f.side == "BUY" else gross - fees
        if Decimal(f.net_amount) != want:
            problems.append(f"fill {f.id}: net amount {f.net_amount} != gross and costs {want}")
        if e is None:
            problems.append(f"fill {f.id}: no cash entry")
        elif Decimal(e.amount) != Decimal(f.net_amount):
            problems.append(f"fill {f.id}: cash entry {e.amount} != net amount {f.net_amount}")
    pos = {p.security_id: p.quantity for p in session.scalars(select(Position).where(Position.account_id == account_id))}
    for sid in sorted(set(held) | set(pos)):
        if held.get(sid, 0) != pos.get(sid, 0):
            problems.append(f"security {sid}: position {pos.get(sid, 0)} != fills {held.get(sid, 0)}")
        if held.get(sid, 0) < 0:
            problems.append(f"security {sid}: sold more than bought")

    return {"account_id": account_id, "cash": str(bal), "fills": len(fills), "open_positions": sum(1 for q in pos.values() if q),
            "problems": problems, "ok": not problems}
