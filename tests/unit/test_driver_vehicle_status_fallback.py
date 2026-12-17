"""driver_vehicle_status: my-vehicle 404 → by-plate fallback (driver demo)."""

from __future__ import annotations

import json

from cuong_agent.cms.vehicle_answer import compose_driver_vehicle_status, phone_last4_of
from cuong_agent.testing.inprocess_cms import FakeCmsBackend


def test_plate_only_my_vehicle_404_falls_back_to_by_plate_newest() -> None:
    backend = FakeCmsBackend()
    # 30G57372 không có trong driver my-vehicle → NOT_FOUND
    my = json.loads(backend.get_my_vehicle(plate="30G57372"))
    assert my.get("success") is False
    assert my.get("code") == "NOT_FOUND"

    raw = backend.driver_vehicle_status(plate="30G57372")
    data = json.loads(raw)
    assert data.get("success") is not False
    assert data.get("vehicleNumber") == "30G57372"
    # Newest trip is 8695 B6
    assert data.get("id") == 8695
    assert "B6" in str(data.get("currentStageLabelVi") or data.get("flowStageLabel") or "")
    assert "B6" in (data.get("stepMarkdown") or "")
    assert "30G57372" in (data.get("stepMarkdown") or "")


def test_plate_plus_matching_phone_selects_trip_not_newest() -> None:
    backend = FakeCmsBackend()
    raw = backend.driver_vehicle_status(plate="30G57372", phoneLast4="7171")
    data = json.loads(raw)
    assert data.get("success") is not False
    assert data.get("id") == 8601
    assert phone_last4_of(data.get("phoneNumber")) == "7171"
    assert "B5" in (data.get("stepMarkdown") or "")
    assert "B6" not in (data.get("stepMarkdown") or "")


def test_plate_plus_phone_mismatch_no_matching_trip() -> None:
    backend = FakeCmsBackend()
    raw = backend.driver_vehicle_status(plate="30G57372", phoneLast4="0000")
    data = json.loads(raw)
    assert data.get("success") is False
    assert data.get("code") == "NOT_FOUND"
    msg = str(data.get("messageVi") or data.get("message") or "")
    assert "7171" not in msg or "0000" in msg
    assert "0000" in msg
    assert "30G57372" in msg


def test_compose_plate_only_fallback_pure() -> None:
    my_err = {
        "success": False,
        "code": "NOT_FOUND",
        "message": "Không tìm thấy xe phù hợp",
    }
    by_plate = {
        "items": [
            {
                "id": 2,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0912345611",
                "flowStageLabel": "B6 — Cân ra",
                "registerDateOnline": "2026-12-14T08:36:00",
                "driverName": "A",
                "NetWeightKg": 1000.0,
            },
            {
                "id": 1,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0901237171",
                "flowStageLabel": "B5 — Máng xuất hàng",
                "registerDateOnline": "2026-12-09T08:21:20",
                "driverName": "B",
                "NetWeightKg": 2000.0,
            },
        ]
    }
    out = compose_driver_vehicle_status(
        plate="30G57372",
        phone_last4=None,
        my_vehicle_result=my_err,
        by_plate_result=by_plate,
    )
    assert out.get("id") == 2
    assert "B6" in str(out.get("stepMarkdown") or "")


def test_compose_plate_phone_same_plate_via_phone_only() -> None:
    """my(plate+phone) 404 nhưng phone-only resolve cùng biển → dùng trip khớp."""
    my_err = {"success": False, "code": "NOT_FOUND", "message": "Không tìm thấy"}
    phone_ok = {
        "found": True,
        "vehicleNumber": "30G57372",
        "registrationTime": "2026-12-09T08:21:20",
        "currentStageLabelVi": "B5 — Máng xuất hàng",
    }
    by_plate = {
        "items": [
            {
                "id": 8695,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0912345611",
                "flowStageLabel": "B6 — Cân ra",
                "registerDateOnline": "2026-12-14T08:36:00",
            },
            {
                "id": 8601,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0901237171",
                "driverName": "LÊ VĂN D",
                "flowStageLabel": "B5 — Máng xuất hàng",
                "registerDateOnline": "2026-12-09T08:21:20",
                "NetWeightKg": 17200.0,
            },
        ]
    }
    out = compose_driver_vehicle_status(
        plate="30G57372",
        phone_last4="7171",
        my_vehicle_result=my_err,
        by_plate_result=by_plate,
        my_vehicle_phone_only=phone_ok,
    )
    assert out.get("success") is not False
    assert out.get("id") == 8601
    assert "B5" in (out.get("stepMarkdown") or "")
    assert "B6" not in (out.get("stepMarkdown") or "")


def test_compose_plate_phone_resolves_different_plate() -> None:
    my_err = {"success": False, "code": "NOT_FOUND", "message": "Không tìm thấy"}
    phone_other = {
        "found": True,
        "vehicleNumber": "61C12345",
        "currentStageLabelVi": "B1",
    }
    by_plate = {
        "items": [
            {
                "id": 1,
                "vehicleNumber": "30G57372",
                "phoneNumber": "0901237171",
                "flowStageLabel": "B5 — Máng xuất hàng",
                "registerDateOnline": "2026-12-09T08:21:20",
            }
        ]
    }
    out = compose_driver_vehicle_status(
        plate="30G57372",
        phone_last4="4567",
        my_vehicle_result=my_err,
        by_plate_result=by_plate,
        my_vehicle_phone_only=phone_other,
    )
    assert out.get("success") is False
    assert "61C12345" in str(out.get("messageVi") or out.get("message") or "")
    assert "30G57372" in str(out.get("messageVi") or out.get("message") or "")
