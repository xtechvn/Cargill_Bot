"""Định dạng kg CMS + resolve net - không suy từ cân vào/ra."""

from __future__ import annotations

from cuong_agent.cms.weights import format_kg_vi, resolve_net_weight_kg, weight_context_block


def test_format_kg_vi() -> None:
    assert format_kg_vi(57702) == "57,702 kg"
    assert format_kg_vi(5375) == "5,375 kg"
    assert format_kg_vi(20875) == "20,875 kg"
    assert format_kg_vi(None) is None


def test_resolve_net_weight_prefers_net_weight_kg() -> None:
    assert resolve_net_weight_kg({"netWeightKg": 57702, "obdNetWeightTotal": 1}) == 57702.0
    assert resolve_net_weight_kg({"NetWeightKg": 5375.0}) == 5375.0


def test_never_derive_net_from_weigh_in_out() -> None:
    """Weigh-out - weigh-in phải bị bỏ qua khi không có NetWeightKg."""
    raw = {"WeighInKg": 12000.0, "WeighOutKg": 17375.0, "vehicleNumber": "50H75528"}
    assert resolve_net_weight_kg(raw) is None
    # Even if difference equals a known golden - still None without NetWeightKg
    assert resolve_net_weight_kg({"vehicleWeightIn": 100, "vehicleWeightOut": 5475}) is None


def test_golden_89c_8690() -> None:
    raw = {
        "id": 8690,
        "vehicleNumber": "89C57182",
        "registerDateOnline": "2026-12-13T10:00:00",
        "NetWeightKg": 57702.0,
        "WeighInKg": 18000.0,
        "WeighOutKg": 75702.0,
    }
    out = weight_context_block(raw)
    assert out["netWeightKgDisplay"] == "57,702 kg"
    assert out["weighInKgDisplay"] == "18,000 kg"
    assert "89C57182" in out["_answer_rule"]
    assert "KHÔNG" in out["_answer_rule"]


def test_golden_50h_8681_and_8570() -> None:
    assert resolve_net_weight_kg({"id": 8681, "NetWeightKg": 5375}) == 5375.0
    assert format_kg_vi(5375) == "5,375 kg"
    assert resolve_net_weight_kg({"id": 8570, "NetWeightKg": 20875}) == 20875.0
    assert format_kg_vi(20875) == "20,875 kg"
