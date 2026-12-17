"""Contract driver lookup plate OR phoneLast4 - khớp CMS PR #4 (43953ac)."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.driver_identity import mask_plate, validate_driver_identity
from cuong_agent.cms.errors import CmsApiError
from cuong_agent.cms.models import DriverAmbiguousMatch, DriverVehicleView
from cuong_agent.testing.fake_cms_http import DRIVER_KEY, READ_KEY, WRITE_KEY, make_transport
from cuong_agent.testing.inprocess_cms import FakeCmsBackend


def _client() -> CmsChatbotClient:
    transport, _ = make_transport()
    settings = CmsSettings(
        cms_api_base_url="http://cms.test",
        cms_api_key=SecretStr(WRITE_KEY),
        cms_api_read_key=SecretStr(READ_KEY),
        cms_api_driver_key=SecretStr(DRIVER_KEY),
        chat_mode="driver",
    )
    return CmsChatbotClient(settings, transport=transport, key_role="driver")  # type: ignore[arg-type]


def test_mask_plate_format() -> None:
    assert mask_plate("30G57371") == "30G***71"
    assert mask_plate("61C-12345") == "61C***45"


def test_validate_neither() -> None:
    ok, err, _, _ = validate_driver_identity(None, None)
    assert not ok
    assert err and "biển số" in err.lower()


def test_http_plate_only_200() -> None:
    with _client() as client:
        data = client.get_my_vehicle(plate="61C-12345")
    parsed = DriverVehicleView.model_validate(data)
    assert parsed.vehicleNumber == "61C12345"


def test_http_both_200() -> None:
    with _client() as client:
        data = client.get_my_vehicle(plate="61C12345", phone_last4="4567")
    assert data["vehicleNumber"] == "61C12345"


def test_http_neither_400() -> None:
    with _client() as client, pytest.raises(CmsApiError) as ei:
        client.get_my_vehicle()
    assert ei.value.status_code == 400
    assert ei.value.code == "VALIDATION_ERROR"


def test_http_phone_only_ambiguous_409() -> None:
    with _client() as client, pytest.raises(CmsApiError) as ei:
        client.get_my_vehicle(phone_last4="4567")
    assert ei.value.status_code == 409
    assert ei.value.code == "AMBIGUOUS"
    amb = DriverAmbiguousMatch.model_validate(ei.value.data)
    assert amb.matchStatus == "ambiguous"
    assert amb.matchCount >= 2
    assert all("***" in p for p in amb.maskedPlates)
    assert amb.plates
    assert all("***" not in p for p in amb.plates)
    assert "biển" in amb.messageVi.lower()
    llm = ei.value.to_llm_message()
    assert "50H18257" in llm
    assert "50H-182.57" not in llm
    assert "Biển đã che" not in llm
    assert "Lỗi CMS" not in llm
    assert "HTTP" not in llm
    assert "[AMBIGUOUS]" not in llm
    user = ei.value.to_user_message()
    assert "Lỗi CMS" not in user
    assert "NOT_FOUND" not in user


def test_http_not_found_404() -> None:
    with _client() as client, pytest.raises(CmsApiError) as ei:
        client.get_my_vehicle(plate="99Z00000")
    assert ei.value.status_code == 404
    assert ei.value.code == "NOT_FOUND"


def test_http_queue_call_inspection_same_identity() -> None:
    with _client() as client:
        q = client.get_queue_position(plate="61C12345")
        c = client.get_call_status(plate="61C12345")
        i = client.get_driver_inspection(plate="61C12345")
    assert q["position"] == 3
    assert c["calledToScale"] is False
    assert i["status"] == 2


def test_inprocess_ambiguous_shape() -> None:
    backend = FakeCmsBackend()
    raw = backend.get_my_vehicle(phoneLast4="4567")
    import json

    payload = json.loads(raw)
    assert payload["code"] == "AMBIGUOUS"
    amb = DriverAmbiguousMatch.model_validate(payload["data"])
    assert amb.matchCount == len(amb.maskedPlates) == 2
    assert amb.plates
    assert all("***" not in p for p in amb.plates)
