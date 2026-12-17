"""Contract get_vehicle_weights + golden nets."""

from __future__ import annotations

import json

import pytest
from pydantic import SecretStr

from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.errors import CmsApiError
from cuong_agent.cms.weights import format_kg_vi, resolve_net_weight_kg
from cuong_agent.testing.fake_cms_http import DRIVER_KEY, READ_KEY, WRITE_KEY, make_transport
from cuong_agent.testing.inprocess_cms import FakeCmsBackend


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


@pytest.mark.parametrize(
    ("vid", "plate", "net"),
    [
        (8690, "89C57182", 57702.0),
        (8681, "50H75528", 5375.0),
        (8570, "50H75528", 20875.0),
    ],
)
def test_http_vehicle_weights_golden(vid: int, plate: str, net: float) -> None:
    with _client() as client:
        data = client.get_vehicle_weights(vid)
    assert data["vehicleNumber"] == plate
    assert resolve_net_weight_kg(data) == net
    assert format_kg_vi(net) is not None


def test_inprocess_by_plate_has_net_weight_kg() -> None:
    backend = FakeCmsBackend()
    raw = json.loads(backend.get_vehicle_by_plate("50H75528"))
    items = raw["items"]
    assert len(items) == 2
    by_id = {int(x["id"]): x for x in items}
    assert by_id[8681]["netWeightKg"] == 5375.0
    assert by_id[8570]["netWeightKg"] == 20875.0
    w = json.loads(backend.get_vehicle_weights(8690))
    assert w["NetWeightKg"] == 57702.0


def test_http_weights_missing_404() -> None:
    with _client() as client, pytest.raises(CmsApiError) as ei:
        client.get_vehicle_weights(999999)
    assert ei.value.status_code == 404
