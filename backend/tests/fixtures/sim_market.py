"""SYNTHETIC market rows for the PHASE 3 simulation tests (hand-built, constant price unless overridden)."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D

from aqt.data.pit import TPE
from aqt.data.tw_rules import price_limits
from aqt.db import session_scope
from aqt.models import DailyPrice, Security

START = date(2024, 1, 1)


def days(n=40):
    out, d = [], START
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = days(90)


def make(engine, specs: dict[str, dict]) -> dict[str, int]:
    """specs: code -> {day_index: (open, close, volume)}. Default bar: 100 / 100 / 1,000,000 shares."""
    ids = {}
    with session_scope(engine) as s:
        for code, over in specs.items():
            sec = Security(code=code, market="TWSE", name=f"SYN{code}", security_type="STOCK", status="ACTIVE")
            s.add(sec)
            s.flush()
            ids[code] = sec.id
            prev = None
            for i, d in enumerate(DAYS):
                o, c, v = over.get(i, (100.0, 100.0, 1_000_000))
                lu, ld = price_limits(D(str(prev))) if prev is not None else (None, None)
                s.add(DailyPrice(security_id=sec.id, trade_date=d, open=D(str(o)), high=D(str(max(o, c))),
                                 low=D(str(min(o, c))), close=D(str(c)), volume=v, turnover=int(v * c),
                                 prev_close=D(str(prev)) if prev else None, limit_up=lu, limit_down=ld,
                                 adj_factor=1, source="SYNTHETIC",
                                 available_at=datetime.combine(d, time(14, 30), tzinfo=TPE)))
                prev = c
    return ids
