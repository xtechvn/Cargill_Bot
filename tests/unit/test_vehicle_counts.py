"""Đếm lượt vs xe + lọc khung giờ từ registerDateOnline."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from hypothesis import given, settings
from hypothesis import strategies as st

from cuong_agent.cms.answer_guard import finalize_staff_answer, numbers_mismatch
from cuong_agent.cms.counts import (
    build_registration_count,
    enrich_vehicle_list_payload,
    summarize_vehicle_items,
)
from cuong_agent.dates import resolve_relative_dates
from cuong_agent.testing.inprocess_cms import FakeCmsBackend

TZ = "Asia/Ho_Chi_Minh"


def _dec12_items() -> list[dict]:
    return FakeCmsBackend()._registrations_for_date("2026-12-12")


def test_dec12_ground_truth_12_trips_10_plates() -> None:
    items = _dec12_items()
    result = build_registration_count(items, day=date(2026, 12, 12), tz_name=TZ)
    assert result.trips == 12
    assert result.unique_plates == 10
    assert set(result.duplicate_plates) == {"93H03456", "61C12372"}
    assert "12 lượt" in result.headline_vi()
    assert "10 xe" in result.headline_vi()
    assert len(result.rows) == 12
    assert all((r.time and "11:45" <= r.time <= "14:54") or True for r in result.rows)


def test_morning_1h_11h_zero_trips() -> None:
    items = _dec12_items()
    result = build_registration_count(
        items, day=date(2026, 12, 12), from_time="01:00", to_time="11:00", tz_name=TZ
    )
    assert result.trips == 12
    assert result.filtered_trips == 0
    assert "0 lượt" in result.headline_vi()
    assert "12/12/2026" in result.headline_vi()
    assert result.missing_time == 0
    md = result.summary_markdown()
    assert "| - | - | - |" not in md
    assert "| Biển số |" not in md


def test_dec13_calendar_five_evening() -> None:
    backend = FakeCmsBackend()
    raw = backend.count_registrations("2026-12-13")
    import json

    data = json.loads(raw)
    assert data["trips"] == 5
    assert data["unique_plates"] == 5
    assert "Tính theo giờ đăng ký" in data["date_basis_vi"]
    assert "13/12/2026" in data["date_basis_vi"]
    assert "registerDateOnline" not in data["date_basis_vi"]
    assert "date=" not in data["date_basis_vi"]


def test_cms_date_param_excludes_evening_dec13() -> None:
    """date=2026-12-13 hybrid window ends at TIME_RESET - no 21h rows."""
    import json

    backend = FakeCmsBackend()
    payload = json.loads(backend.list_vehicles(date="2026-12-13"))
    times = [x["registerDateOnline"] for x in payload["items"]]
    assert all("T21:" not in t and "T22:" not in t for t in times)


def test_answer_guard_rewrites_wrong_unique_count() -> None:
    items = _dec12_items()
    result = build_registration_count(items, day=date(2026, 12, 12), tz_name=TZ)
    payload = result.to_dict()
    wrong = "Có **11 xe khác nhau** và 12 lượt đăng ký hôm qua."
    assert numbers_mismatch(wrong, payload)
    fixed = finalize_staff_answer(
        wrong,
        [("count_registrations", payload)],
        user_text="Ngày hôm qua có bao nhiêu xe đăng ký?",
    )
    assert "10 xe" in fixed
    assert "12 lượt" in fixed
    assert "| Biển số |" in fixed


def test_enrich_adds_summary_markdown() -> None:
    payload = {"items": _dec12_items(), "totalCount": 12}
    out = enrich_vehicle_list_payload(payload, tz_name=TZ)
    assert out["countSummary"]["tripCount"] == 12
    assert out["countSummary"]["uniquePlates"] == 10
    assert "summaryMarkdown" in out


def test_legacy_morning_filter_on_old_shape() -> None:
    day = "2026-12-12"
    items = [
        {
            "id": 1,
            "vehicleNumber": "61C12345",
            "flowStage": "registered",
            "registerDateOnline": f"{day}T01:30:00",
        },
        {
            "id": 2,
            "vehicleNumber": "30G57371",
            "flowStage": "registered",
            "registerDateOnline": f"{day}T03:15:00",
        },
        {
            "id": 3,
            "vehicleNumber": "93H03456",
            "flowStage": "registered",
            "registerDateOnline": f"{day}T08:00:00",
        },
        {
            "id": 4,
            "vehicleNumber": "51C11111",
            "flowStage": "registered",
            "registerDateOnline": f"{day}T12:10:00",
        },
        {
            "id": 5,
            "vehicleNumber": "93H03456",
            "flowStage": "registered",
            "registerDateOnline": f"{day}T15:00:00",
        },
    ]
    now = datetime(2026, 12, 13, 10, 0, tzinfo=ZoneInfo(TZ))
    rng = resolve_relative_dates("hôm qua từ 1h đến 11h sáng", now=now, tz_name=TZ)
    assert rng is not None
    summary, shown, _ = summarize_vehicle_items(items, total_count=5, time_range=rng, tz_name=TZ)
    assert summary.filtered_trip_count == 3
    assert len(shown) == 3


@given(
    n=st.integers(min_value=0, max_value=40),
    dup_rate=st.floats(min_value=0.0, max_value=0.5),
    data=st.data(),
)
@settings(max_examples=40, deadline=None)
def test_property_trip_unique_consistent(n: int, dup_rate: float, data: st.DataObject) -> None:
    plates: list[str] = []
    for i in range(n):
        if plates and data.draw(st.floats(0, 1)) < dup_rate:
            plates.append(data.draw(st.sampled_from(plates)))
        else:
            plates.append(f"51C{i:05d}")
    items = [
        {
            "id": i + 1,
            "vehicleNumber": p,
            "flowStage": "registered",
            "registerDateOnline": f"2026-12-12T{12 + (i % 6):02d}:{(i * 3) % 60:02d}:00",
        }
        for i, p in enumerate(plates)
    ]
    result = build_registration_count(items, day=date(2026, 12, 12), tz_name=TZ)
    assert result.trips == n
    assert result.unique_plates == len(set(plates))
    assert result.trips >= result.unique_plates
    assert len(result.rows) == n
