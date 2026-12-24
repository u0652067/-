"""sync_calendar must store the requested year's holiday table, never another year's.

Payloads below are SYNTHETIC (shape copied from TWSE holidaySchedule; dates chosen for the test).
"""
from datetime import date

import pytest
from sqlalchemy import select

from aqt.data import pipeline
from aqt.data.sources import twse
from aqt.models.market import TradingCalendar


def _table(year_roc: int, rows):  # SYNTHETIC
    return {"stat": "ok", "title": f"{year_roc} 年市場開休市日期", "fields": ["日期", "名稱", "說明"], "data": rows}


def test_request_selects_year_by_date_param():
    url, params = twse.holidays_request(2026)
    assert url.endswith("/holidaySchedule/holidaySchedule")
    assert params["date"] == "20260101" and "queryYear" not in params


def test_sync_stores_requested_year(engine, fetcher, router):
    router.override["/holidaySchedule"] = _table(115, [
        ["2026-12-25", "行憲紀念日", "依規定放假1日。"],
        ["2027-01-01", "中華民國開國紀念日", "跨年列"],  # stray next-year row is dropped
    ])
    assert pipeline.sync_calendar(engine, 2026, fetcher=fetcher) == 2  # TWSE + TPEX
    assert "date=20260101" in router.calls[-1]
    with engine.connect() as c:
        rows = c.execute(select(TradingCalendar.cal_date, TradingCalendar.is_trading_day)).all()
    assert set(rows) == {(date(2026, 12, 25), False)}


def test_sync_refuses_wrong_year_table(engine, fetcher, router):
    router.override["/holidaySchedule"] = _table(116, [["2027-01-01", "中華民國開國紀念日", ""]])
    with pytest.raises(ValueError, match="2026"):
        pipeline.sync_calendar(engine, 2026, fetcher=fetcher)
    with engine.connect() as c:
        assert c.execute(select(TradingCalendar.cal_date)).all() == []
