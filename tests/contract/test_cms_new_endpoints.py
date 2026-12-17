"""Contract tests endpoint mới (driver + staff reads) — fake HTTP."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.errors import CmsApiError
from cuong_agent.cms.models import DriverVehicleView, WeighApproval
from cuong_agent.testing.fake_cms_http import DRIVER_KEY, READ_KEY, WRITE_KEY, make_transport


def _client(*, role: str = "read") -> CmsChatbotClient:
    transport, _ = make_transport()
    settings = CmsSettings(
        cms_api_base_url="http://cms.test",
        cms_api_key=SecretStr(WRITE_KEY),
        cms_api_read_key=SecretStr(READ_KEY),
        cms_api_driver_key=SecretStr(DRIVER_KEY),
        chat_mode="driver" if role == "driver" else "staff",
    )
    return CmsChatbotClient(settings, transport=transport, key_role=role)  # type: ignore[arg-type]


def test_driver_my_vehicle_ok() -> None:
    with _client(role="driver") as client:
        data = client.get_my_vehicle("61C-12345", "4567")
    parsed = DriverVehicleView.model_validate(data)
    assert parsed.found is True
    assert parsed.vehicleNumber == "61C12345"


def test_driver_mismatch_not_found() -> None:
    with _client(role="driver") as client:
        try:
            client.get_my_vehicle("61C-99999", "0000")
            raised = False
        except CmsApiError as exc:
            raised = True
            assert exc.code == "NOT_FOUND"
    assert raised


def test_staff_new_reads() -> None:
    with _client(role="read") as client:
        board = client.get_troughs_board()
        ex = client.get_weighing_exceptions("2026-12-13")
        insp = client.get_inspections_expiring(7)
        obd = client.get_obd_daily("2026-12-13")
        detail = client.get_vehicle(1234)
    assert board[0]["troughType"] == 1
    assert ex[0]["approvalStatus"] == "PM REVIEWED"
    assert insp[0]["plateNumber"] == "61C88888"
    assert obd[0]["delivery"] == 9001
    wa = WeighApproval.model_validate(detail["weighApproval"])
    assert wa.status == "OK"


def test_driver_key_forbidden_on_staff_list() -> None:
    transport, handler = make_transport()
    settings = CmsSettings(
        cms_api_base_url="http://cms.test",
        cms_api_read_key=SecretStr(READ_KEY),
        cms_api_driver_key=SecretStr(DRIVER_KEY),
    )
    # Force driver key on a staff call by constructing headers via low-level request
    with CmsChatbotClient(settings, transport=transport, key_role="driver") as client:
        # Client maps default driver role — list_vehicles still sends role=read internally
        data = client.list_vehicles()
    assert data["totalCount"] == 1
    # Explicit: driver key against staff path should 403 in fake
    req = httpx.Request(
        "GET", "http://cms.test/api/chatbot/vehicles", headers={"X-Api-Key": DRIVER_KEY}
    )
    resp = handler(req)
    assert resp.status_code == 403
