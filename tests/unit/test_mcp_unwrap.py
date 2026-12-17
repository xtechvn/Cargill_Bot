"""Unwrap MCP text-block envelopes — the real adapter shape."""

from __future__ import annotations

import json

from cuong_agent.cms.answer_guard import (
    finalize_staff_answer,
    is_count_list_intent,
    restore_full_plates,
    sanitize_raw_codes,
)
from cuong_agent.cms.counts import extract_items
from cuong_agent.cms.mcp_unwrap import tool_content_to_json_str, unwrap_mcp_text_blocks
from cuong_agent.cms.stages import annotate_and_enrich_tool_content
from cuong_agent.cms.weights import NET_UNAVAILABLE_VI, resolve_net_weight_kg
from cuong_agent.testing.inprocess_cms import FakeCmsBackend


def _mcp_wrap(inner: str | dict) -> dict:
    text = inner if isinstance(inner, str) else json.dumps(inner, ensure_ascii=False)
    return {"items": [{"type": "text", "id": "b1", "text": text}]}


def test_unwrap_dict_items_text_blocks() -> None:
    inner = {"items": [{"id": 1, "vehicleNumber": "61C12345", "flowStage": "factory"}]}
    wrapped = _mcp_wrap(inner)
    out = unwrap_mcp_text_blocks(json.dumps(wrapped))
    assert out["items"][0]["vehicleNumber"] == "61C12345"


def test_unwrap_bare_list_of_blocks() -> None:
    inner = {"trips": 12, "unique_plates": 10}
    blocks = [{"type": "text", "id": "x", "text": json.dumps(inner)}]
    out = unwrap_mcp_text_blocks(blocks)
    assert out["trips"] == 12


def test_enrich_does_not_treat_mcp_wrapper_as_one_vehicle() -> None:
    backend = FakeCmsBackend()
    real = json.loads(backend.list_vehicles(date="2026-12-12"))
    wrapped = json.dumps(_mcp_wrap(real), ensure_ascii=False)
    enriched = annotate_and_enrich_tool_content(wrapped)
    parsed = json.loads(enriched)
    items, _total = extract_items(parsed)
    assert len(items) == 12
    cs = parsed.get("countSummary") or {}
    assert cs.get("tripCount") == 12
    assert cs.get("uniquePlates") == 10
    assert "1 lượt đăng ký, 0 xe" not in (parsed.get("summaryMarkdown") or "")


def test_finalize_does_not_append_count_table_to_weight_answer() -> None:
    list_payload = {
        "items": [{"id": 1, "vehicleNumber": "61C12345", "flowStage": "factory"}],
        "countSummary": {
            "tripCount": 1,
            "uniquePlates": 1,
            "headlineVi": "1 lượt đăng ký, 1 xe khác nhau",
        },
        "summaryMarkdown": "**1 lượt đăng ký, 1 xe khác nhau**\n\n| Biển số |",
    }
    llm = "Xe 89C57182 (id 8690): Net Weight 57,702 kg."
    out = finalize_staff_answer(
        llm,
        [("list_vehicles", json.dumps(list_payload))],
        user_text="Xe 89C57182 net weight bao nhiêu?",
    )
    assert "1 lượt đăng ký" not in out
    assert "57,702" in out


def test_count_intent_rewrites_and_weight_intent_skips() -> None:
    assert is_count_list_intent("Ngày 12/12 có bao nhiêu xe đăng ký?")
    assert not is_count_list_intent("Xe 89C57182 net weight bao nhiêu?")


def test_reject_invented_counts_without_tool() -> None:
    out = finalize_staff_answer(
        "Hôm nay có 0 lượt đăng ký.",
        [],
        user_text="Ngày 13/12 có bao nhiêu xe đăng ký?",
    )
    assert "bịa" in out.lower() or "count_registrations" in out


def test_zero_net_without_deliveries_unavailable() -> None:
    assert resolve_net_weight_kg({"NetWeightKg": 0, "obdList": []}) is None
    assert resolve_net_weight_kg({"obdNetWeightTotal": 0}) is None
    out = finalize_staff_answer(
        "Net 0 kg",
        [
            (
                "get_vehicle_weights",
                json.dumps({"vehicleNumber": "61C12345", "NetWeightKg": 0, "deliveries": []}),
            )
        ],
        user_text="Xe 61C12345 net weight?",
    )
    assert "0 kg" not in out.lower() or "chưa" in out.lower()
    assert NET_UNAVAILABLE_VI.split(".")[0] in out or "chưa có" in out.lower()


def test_restore_full_plates_staff() -> None:
    text = "Xe 61C***72 đang ở bước Đã cân ra."
    tools = [
        (
            "get_vehicle_by_plate",
            json.dumps({"items": [{"vehicleNumber": "61C12372", "id": 1}]}),
        )
    ]
    assert "61C12372" in restore_full_plates(text, tools)
    assert "***" not in restore_full_plates(text, tools)


def test_sanitize_stage_and_isoccupied() -> None:
    raw = "Xe ở weighed_out, isOccupied: false"
    out = sanitize_raw_codes(raw)
    assert "weighed_out" not in out
    assert "Đã cân ra" in out
    assert "Trống" in out
    assert "isOccupied" not in out


def test_tool_content_to_json_str_roundtrip() -> None:
    inner = {"trips": 5, "unique_plates": 4}
    s = tool_content_to_json_str(_mcp_wrap(inner))
    assert json.loads(s)["trips"] == 5


def test_wrap_tool_unwrap_mcp_adapter_shape() -> None:
    from langchain_core.tools import tool as lc_tool

    from cuong_agent.cms.mcp_unwrap import wrap_tool_unwrap_mcp

    inner_json = json.dumps(
        {"items": [{"id": 1, "vehicleNumber": "61C12345", "flowStage": "factory"}]},
        ensure_ascii=False,
    )

    @lc_tool
    def list_vehicles(date: str = "") -> str:
        """list"""
        del date
        return json.dumps({"items": [{"type": "text", "id": "t1", "text": inner_json}]})

    wrapped = wrap_tool_unwrap_mcp(list_vehicles)
    raw = wrapped.invoke({"date": "2026-12-12"})
    parsed = json.loads(raw)
    assert parsed["items"][0]["vehicleNumber"] == "61C12345"
    enriched = json.loads(annotate_and_enrich_tool_content(raw))
    assert enriched["countSummary"]["tripCount"] == 1
