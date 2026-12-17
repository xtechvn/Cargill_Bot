"""Contract GET /vehicles/audio + /vehicles/{id}/audio."""

from __future__ import annotations

import json

import pytest
from pydantic import SecretStr

from cuong_agent.cms.audio import render_audio_markdown
from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.errors import CmsApiError
from cuong_agent.cms.models import VehicleAudioResponse
from cuong_agent.testing.fake_cms_http import DRIVER_KEY, READ_KEY, WRITE_KEY, make_transport
from cuong_agent.testing.inprocess_cms import FakeCmsBackend

SCALE_50H = "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28.mp3"
SCALE_89C = "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/audio8690_89c57182_1.mp3"


def _client() -> CmsChatbotClient:
    transport, _ = make_transport()
    settings = CmsSettings(
        cms_api_base_url="http://cms.test",
        cms_api_key=SecretStr(WRITE_KEY),
        cms_api_read_key=SecretStr(READ_KEY),
        cms_api_driver_key=SecretStr(DRIVER_KEY),
        chat_mode="staff",
    )
    return CmsChatbotClient(settings, transport=transport, key_role="read")


def test_http_audio_by_plate_50h() -> None:
    with _client() as client:
        data = client.get_vehicle_audio(plate="50H75528", check_reachable=True)
    parsed = VehicleAudioResponse.model_validate(data)
    assert parsed.plate == "50H75528"
    assert parsed.latest.get("scaleAudioUrl") == SCALE_50H
    md = render_audio_markdown(data)
    assert SCALE_50H in md


def test_http_audio_by_id_89c() -> None:
    with _client() as client:
        data = client.get_vehicle_audio(vehicle_id=8690, check_reachable=True)
    assert data["plate"] == "89C57182"
    assert data["latest"]["scaleAudioUrl"] == SCALE_89C
    assert data["latest"].get("troughAudioReachable") is False


def test_http_audio_validation_400() -> None:
    with _client() as client, pytest.raises(CmsApiError) as ei:
        client.get_vehicle_audio(check_reachable=True)
    assert ei.value.status_code == 400
    assert ei.value.code == "VALIDATION_ERROR"


def test_http_audio_not_found_404() -> None:
    with _client() as client, pytest.raises(CmsApiError) as ei:
        client.get_vehicle_audio(plate="99Z00000", check_reachable=True)
    assert ei.value.status_code == 404
    assert ei.value.code == "NOT_FOUND"


def test_inprocess_by_plate_and_id() -> None:
    backend = FakeCmsBackend()
    by_plate = json.loads(backend.get_vehicle_audio(plate="50H-75528"))
    assert by_plate["plate"] == "50H75528"
    by_id = json.loads(backend.get_vehicle_audio(vehicle_id=8690))
    assert by_id["plate"] == "89C57182"
