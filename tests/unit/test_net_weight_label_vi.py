"""Vehicle cards must say Khối lượng hàng, not Net weight."""

from __future__ import annotations

from cuong_agent.cms.answer_guard import sanitize_raw_codes
from cuong_agent.cms.vehicle_answer import render_vehicle_info_markdown
from cuong_agent.cms.weights import NET_UNAVAILABLE_VI


def test_card_label_vietnamese() -> None:
    md = render_vehicle_info_markdown(
        {
            "vehicleNumber": "30G57371",
            "flowStageLabel": "Đã vào nhà máy",
            "NetWeightKg": 1000.0,
            "driverName": "A",
            "phoneNumber": "0901234567",
            "registerDateOnline": "2026-12-15T08:00:00",
        },
        step_only=False,
    )
    assert "Khối lượng hàng" in md
    assert "Net weight" not in md
    assert "Net Weight" not in md


def test_sanitize_rewrites_english_net_weight() -> None:
    out = sanitize_raw_codes("- Net weight: 1,000 kg")
    assert "Khối lượng hàng" in out
    assert "Net weight" not in out


def test_unavailable_message_vietnamese() -> None:
    assert "Khối lượng hàng" in NET_UNAVAILABLE_VI
    assert "Net Weight" not in NET_UNAVAILABLE_VI
