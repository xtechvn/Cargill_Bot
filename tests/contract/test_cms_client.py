"""Contract tests CMS client — fake HTTP từ golden fixtures (docs/chatbot-api.md)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from pydantic import SecretStr

from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.errors import CmsAuthError, CmsForbiddenError
from cuong_agent.cms.models import (
    ListVehiclesParams,
    RegisterVehicleRequest,
    UpdateNotesRequest,
    UpdateStatusRequest,
)

FIXTURES = Path(__file__).parent / "fixtures"
BASE = "http://cms.test"


def _load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _client() -> CmsChatbotClient:
    return CmsChatbotClient(
        CmsSettings(
            cms_api_base_url=BASE,
            cms_api_key=SecretStr("write-key"),
            cms_api_read_key=SecretStr("read-key"),
        )
    )


@respx.mock
def test_list_vehicles_matches_golden() -> None:
    golden = _load("list_vehicles.json")
    route = respx.get(f"{BASE}/api/chatbot/vehicles").mock(
        return_value=httpx.Response(200, json=golden)
    )
    with _client() as client:
        data = client.list_vehicles(ListVehiclesParams(stage="factory", page=1, pageSize=20))
    assert route.called
    assert route.calls.last.request.headers["X-Api-Key"] == "read-key"
    assert data["items"][0]["vehicleNumber"] == "61C12345"
    assert data["totalCount"] == 1


@respx.mock
def test_get_stats_summary_golden() -> None:
    golden = _load("stats_summary.json")
    respx.get(f"{BASE}/api/chatbot/stats/summary").mock(
        return_value=httpx.Response(200, json=golden)
    )
    with _client() as client:
        data = client.get_stats_summary()
    assert data["totalCarUnfinished"] == 40
    assert data["countsByStage"]["registered"] == 10


@respx.mock
def test_get_lookup_golden() -> None:
    golden = _load("lookup_vehicle_status.json")
    respx.get(f"{BASE}/api/chatbot/lookups/VEHICLE_STATUS").mock(
        return_value=httpx.Response(200, json=golden)
    )
    with _client() as client:
        data = client.get_lookup("VEHICLE_STATUS")
    assert data[0]["description"] == "Đã đến NM"


@respx.mock
def test_register_vehicle_uses_write_key() -> None:
    golden = _load("register_inserted.json")
    route = respx.post(f"{BASE}/api/chatbot/vehicles/register").mock(
        return_value=httpx.Response(200, json=golden)
    )
    with _client() as client:
        data = client.register_vehicle(
            RegisterVehicleRequest(plateNumber="61C12345", queueNumber=42)
        )
    assert route.calls.last.request.headers["X-Api-Key"] == "write-key"
    assert data["id"] == 1234
    assert data["alreadyExists"] is False


@respx.mock
def test_update_status_and_notes() -> None:
    respx.post(f"{BASE}/api/chatbot/vehicles/1234/status").mock(
        return_value=httpx.Response(
            200, json={"success": True, "code": "UPDATED", "data": {"ok": True}}
        )
    )
    respx.patch(f"{BASE}/api/chatbot/vehicles/1234/notes").mock(
        return_value=httpx.Response(
            200, json={"success": True, "code": "UPDATED", "data": {"ok": True}}
        )
    )
    with _client() as client:
        assert (
            client.update_vehicle_status(
                1234, UpdateStatusRequest(type=1, status=0, note="Đến cổng")
            )["ok"]
            is True
        )
        assert (
            client.update_vehicle_notes(1234, UpdateNotesRequest(protectNotes="OK"))["ok"] is True
        )


@respx.mock
def test_unauthorized_raises() -> None:
    body = _load("unauthorized.json")
    respx.get(f"{BASE}/api/chatbot/vehicles").mock(return_value=httpx.Response(401, json=body))
    with _client() as client, pytest.raises(CmsAuthError) as ei:
        client.list_vehicles()
    msg = ei.value.to_user_message()
    low = msg.lower()
    assert "api key" in low or "thiếu" in low or "sai" in low or "hợp lệ" in low
    assert "Lỗi CMS" not in msg
    assert "HTTP" not in msg
    assert "UNAUTHORIZED" not in msg


@respx.mock
def test_forbidden_write_raises() -> None:
    body = _load("forbidden.json")
    respx.post(f"{BASE}/api/chatbot/vehicles/register").mock(
        return_value=httpx.Response(403, json=body)
    )
    with _client() as client, pytest.raises(CmsForbiddenError) as ei:
        client.register_vehicle(RegisterVehicleRequest(plateNumber="61C1", queueNumber=1))
    assert ei.value.status_code == 403
    assert "write" in ei.value.to_llm_message().lower() or "FORBIDDEN" in ei.value.code


@respx.mock
def test_get_vehicle_by_plate_and_stage() -> None:
    golden = _load("list_vehicles.json")
    respx.get(url__regex=r".*/vehicles/by-plate/61C12345.*").mock(
        return_value=httpx.Response(200, json=golden)
    )
    respx.get(url__regex=r".*/vehicles/stage/factory.*").mock(
        return_value=httpx.Response(200, json=golden)
    )
    with _client() as client:
        by_plate = client.get_vehicle_by_plate("61C12345")
        by_stage = client.list_vehicles_by_stage("factory", plate="61C")
    assert by_plate["items"][0]["id"] == 1234
    assert by_stage["items"][0]["flowStage"] == "factory"
