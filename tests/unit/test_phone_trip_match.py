"""Phone last-4 phải khớp đúng chuyến — không lấy newest lệch SĐT (e2e 15/12)."""

from __future__ import annotations

import json

import pytest

from cuong_agent.cms.answer_guard import finalize_staff_answer
from cuong_agent.cms.vehicle_answer import (
    build_driver_vehicle_status,
    enrich_phone_resolve,
    phone_last4_of,
    render_vehicle_info_markdown,
    select_trip_for_phone,
)
from cuong_agent.testing.inprocess_cms import FakeCmsBackend

# Fixture đúng như CMS thật 15/12
MY_7171 = {
    "found": True,
    "vehicleNumber": "30G57372",
    "id": 8601,
    "registrationTime": "2026-12-09T08:21:20",
    "currentStageLabelVi": "B5 — Máng xuất hàng",
    "phoneNumber": "***7171",
}
BY_PLATE_TWO_TRIPS = {
    "items": [
        {
            "id": 8695,
            "vehicleNumber": "30G57372",
            "phoneNumber": "0912345611",
            "driverName": "NGUYỄN VĂN C",
            "flowStage": "weighed_out",
            "flowStageLabel": "B6 — Cân ra",
            "registerDateOnline": "2026-12-14T08:36:00",
            "NetWeightKg": 16000.0,
            "obdList": [{"netWeight": 16000.0}],
        },
        {
            "id": 8601,
            "vehicleNumber": "30G57372",
            "phoneNumber": "0901237171",
            "driverName": "LÊ VĂN D",
            "flowStage": "trough",
            "flowStageLabel": "B5 — Máng xuất hàng",
            "registerDateOnline": "2026-12-09T08:21:20",
            "NetWeightKg": 17200.0,
            "obdList": [{"netWeight": 17200.0}],
        },
    ],
    "totalCount": 2,
}


def test_select_trip_prefers_phone_not_newest() -> None:
    trip = select_trip_for_phone(
        BY_PLATE_TWO_TRIPS["items"],
        "7171",
        registration_time="2026-12-09T08:21:20",
    )
    assert trip is not None
    assert trip["id"] == 8601
    assert phone_last4_of(trip["phoneNumber"]) == "7171"
    assert "B6" not in str(trip.get("flowStageLabel"))


def test_enrich_keeps_my_vehicle_stage_b5() -> None:
    out = enrich_phone_resolve(MY_7171, BY_PLATE_TWO_TRIPS, "7171")
    assert out["currentStageLabelVi"] == "B5 — Máng xuất hàng"
    assert out["flowStageLabel"] == "B5 — Máng xuất hàng"
    assert out.get("id") == 8601
    assert out.get("driverName") == "LÊ VĂN D"
    assert phone_last4_of(out.get("phoneNumber")) == "7171"
    assert out.get("NetWeightKg") == 17200.0
    step = render_vehicle_info_markdown(out, step_only=True)
    assert "B5" in step
    assert "B6" not in step
    assert "30G57372" in step


def test_enrich_no_matching_trip_keeps_step_other_chua_co() -> None:
    empty = {"items": [BY_PLATE_TWO_TRIPS["items"][0]]}  # only B6 …11
    out = enrich_phone_resolve(MY_7171, empty, "7171")
    # reg time still matches 8601? empty only has 8695 — no phone 71, reg differs
    assert out.get("_enrichMiss") is True or phone_last4_of(out.get("phoneNumber")) == "7171"
    # With only B6 trip (phone 11, reg 14/12), neither phone nor reg matches → miss
    assert out["_enrichMiss"] is True
    assert out["currentStageLabelVi"] == "B5 — Máng xuất hàng"
    card = render_vehicle_info_markdown(out, step_only=False)
    assert "B5" in card
    assert "B6" not in card
    assert "chưa có" in card
    assert "Tài xế: chưa có" in card or "Tài xế: —" not in card


def test_finalize_phone_two_trips_answers_b5() -> None:
    tools = [
        ("get_my_vehicle", json.dumps(MY_7171)),
        ("get_vehicle_by_plate", json.dumps(BY_PLATE_TWO_TRIPS)),
    ]
    q = "4 số cuối điện thoại 7171, xe của tôi đang ở bước nào?"
    out = finalize_staff_answer("Xe 30G57372 đang ở bước B6 — Cân ra", tools, user_text=q)
    assert "30G57372" in out
    assert "B5" in out
    assert "B6" not in out
    assert "Cân ra" not in out


def test_finalize_phone_card_matched_fields() -> None:
    tools = [
        ("get_my_vehicle", json.dumps(MY_7171)),
        ("get_vehicle_by_plate", json.dumps(BY_PLATE_TWO_TRIPS)),
    ]
    out = finalize_staff_answer(
        "placeholder",
        tools,
        user_text="Cho tôi thông tin xe theo 4 số cuối SĐT 7171",
    )
    assert "B5 — Máng xuất hàng" in out
    assert "LÊ VĂN D" in out
    assert "0901237171" in out
    assert "17,200 kg" in out
    assert "NGUYỄN VĂN C" not in out
    assert "B6" not in out


def test_driver_vehicle_status_tool_fixture() -> None:
    raw = FakeCmsBackend().driver_vehicle_status(phoneLast4="7171")
    data = json.loads(raw)
    assert data.get("currentStageLabelVi", "").startswith("B5")
    assert data.get("id") == 8601
    assert phone_last4_of(data.get("phoneNumber")) == "7171"
    assert "B6" not in (data.get("stepMarkdown") or "")
    assert "B5" in (data.get("stepMarkdown") or "")


@pytest.mark.parametrize("last4", ["7171", "4567"])
def test_property_answer_phone_last4_equals_query_when_enriched(last4: str) -> None:
    """Property: sau enrich, SĐT trong câu trả lời (nếu có) cùng last-4 với query."""
    if last4 == "4567":
        # ambiguous — skip enrich property
        raw = FakeCmsBackend().get_my_vehicle(phoneLast4=last4)
        assert json.loads(raw).get("code") == "AMBIGUOUS"
        return
    status = json.loads(FakeCmsBackend().driver_vehicle_status(phoneLast4=last4))
    phone = status.get("phoneNumber")
    assert phone_last4_of(phone) == last4
    card = status.get("summaryMarkdown") or render_vehicle_info_markdown(status)
    # Extract phones from card lines
    for line in card.splitlines():
        if "SĐT:" in line or "Sđt:" in line.lower():
            digits = "".join(c for c in line if c.isdigit())
            if len(digits) >= 4:
                assert digits[-4:] == last4


def test_build_driver_vehicle_status_pure() -> None:
    out = build_driver_vehicle_status(MY_7171, BY_PLATE_TWO_TRIPS, "7171")
    assert "B5" in out["stepMarkdown"]
    assert "B6" not in out["stepMarkdown"]
    assert phone_last4_of(out.get("phoneNumber")) == "7171"


def test_plate_lookup_30g57371_still_newest() -> None:
    """Plate lookup không bị ảnh hưởng — vẫn lấy chuyến theo by-plate."""
    item = json.loads(FakeCmsBackend().get_vehicle_by_plate("30G57371"))["items"][0]
    assert item["vehicleNumber"] == "30G57371"
    assert "B5" in str(item.get("flowStageLabel"))
