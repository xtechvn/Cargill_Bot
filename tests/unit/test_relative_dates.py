"""Resolve ngày tương đối + clock inject - frozen Asia/Ho_Chi_Minh."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from hypothesis import given, settings
from hypothesis import strategies as st

from cuong_agent.dates import (
    DEFAULT_TZ,
    clock_context_block,
    format_date_vi,
    resolve_relative_dates,
)

TZ = ZoneInfo(DEFAULT_TZ)


def _freeze(y: int, m: int, d: int, hh: int = 15, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=TZ)


def test_hom_qua_on_dec_13() -> None:
    now = _freeze(2026, 12, 13, 10, 0)
    r = resolve_relative_dates("ngày hôm qua có bao nhiêu biển số", now=now)
    assert r is not None
    assert r.date_param.isoformat() == "2026-12-12"
    assert format_date_vi(r.date_param) == "12/12/2026"
    assert "13/12/2026" not in r.label or "hôm qua" in r.label


def test_hom_nay() -> None:
    now = _freeze(2026, 12, 13)
    r = resolve_relative_dates("thống kê hôm nay", now=now)
    assert r is not None
    assert r.date_iso == "2026-12-13"


def test_time_range_morning() -> None:
    now = _freeze(2026, 12, 13, 20, 0)
    r = resolve_relative_dates("ngày hôm qua từ 1h đến 11h sáng", now=now)
    assert r is not None
    assert r.has_time_filter
    assert r.start.hour == 1
    assert r.end.hour == 11
    assert r.date_iso == "2026-12-12"


def test_midnight_boundary_utc_local() -> None:
    # 2026-12-12 17:30 UTC = 2026-12-13 00:30 +07
    utc = datetime(2026, 12, 12, 17, 30, tzinfo=ZoneInfo("UTC"))
    r = resolve_relative_dates("hôm nay", now=utc, tz_name=DEFAULT_TZ)
    assert r is not None
    assert r.date_iso == "2026-12-13"
    r2 = resolve_relative_dates("hôm qua", now=utc, tz_name=DEFAULT_TZ)
    assert r2 is not None
    assert r2.date_iso == "2026-12-12"


def test_clock_block_contains_today_and_yesterday() -> None:
    now = _freeze(2026, 12, 13, 9, 5)
    block = clock_context_block(DEFAULT_TZ, now=now)
    assert "13/12/2026" in block
    assert "12/12/2026" in block
    assert DEFAULT_TZ in block


def test_ddmm_explicit() -> None:
    now = _freeze(2026, 12, 13)
    r = resolve_relative_dates("ngày 05/11/2026 có bao nhiêu xe", now=now)
    assert r is not None
    assert r.date_iso == "2026-11-05"


@given(st.integers(min_value=1, max_value=28))
@settings(max_examples=20, deadline=None)
def test_hom_qua_property(day: int) -> None:
    now = _freeze(2026, 6, day, 12, 0)
    r = resolve_relative_dates("hôm qua", now=now)
    assert r is not None
    assert (now.date() - r.date_param).days == 1
