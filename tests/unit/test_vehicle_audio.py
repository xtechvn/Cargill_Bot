"""Unit: audio parse/render + MCP unwrap + follow-up plate."""

from __future__ import annotations

import json

from cuong_agent.cms.answer_guard import finalize_staff_answer
from cuong_agent.cms.answer_lint import answer_api_jargon_hits, answer_contains_api_jargon
from cuong_agent.cms.audio import (
    AUDIO_NONE_VI,
    AUDIO_UNREACHABLE_VI,
    extract_plate_from_text,
    is_audio_intent,
    normalize_audio_response,
    parse_audio_payload,
    render_audio_markdown,
    resolve_plate_from_context,
)
from cuong_agent.cms.mcp_unwrap import tool_content_to_json_str, unwrap_mcp_text_blocks
from cuong_agent.cms.stages import annotate_and_enrich_tool_content
from cuong_agent.testing.inprocess_cms import FakeCmsBackend

SCALE_50H = "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28.mp3"
TROUGH_50H = (
    "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28_mang.mp3"
)
SCALE_89C = "https://be.cargillbinhduong.vn/uploads/audio/2026/12/13/audio8690_89c57182_1.mp3"


def test_audio_intent() -> None:
    assert is_audio_intent("lấy cho tôi link audio của biển số xe này")
    assert is_audio_intent("cho tôi nghe audio gọi máng xe 89C57182")
    assert not is_audio_intent("net weight bao nhiêu?")


def test_render_50h_links() -> None:
    raw = json.loads(FakeCmsBackend().get_vehicle_audio(plate="50H75528"))
    md = render_audio_markdown(raw)
    assert "50H75528" in md
    assert "Audio gọi cân" in md
    assert "Audio gọi máng" in md
    assert SCALE_50H in md
    assert TROUGH_50H in md
    assert "Audio số máng 4" in md
    assert "https://be.cargillbinhduong.vn/audio/trough/so_4.mp3" in md
    assert not answer_contains_api_jargon(md), answer_api_jargon_hits(md)


def test_render_unreachable_trough_89c() -> None:
    raw = json.loads(FakeCmsBackend().get_vehicle_audio(plate="89C57182"))
    md = render_audio_markdown(raw)
    assert SCALE_89C in md
    assert AUDIO_UNREACHABLE_VI in md
    assert "scaleAudioUrl" not in md


def test_render_none() -> None:
    md = render_audio_markdown({"plate": "61C00000", "trips": [], "history": [], "latest": {}})
    assert md == "Xe 61C00000 chưa có audio."
    md2 = render_audio_markdown({"plate": "", "trips": [], "history": [], "latest": {}})
    assert AUDIO_NONE_VI in md2


def test_reachable_missing_tolerated() -> None:
    payload = {
        "plate": "50H75528",
        "latest": {"scaleAudioUrl": SCALE_50H},
        "trips": [],
        "history": [],
    }
    md = render_audio_markdown(payload)
    assert SCALE_50H in md
    assert AUDIO_UNREACHABLE_VI not in md


def test_nested_url_object_shape() -> None:
    payload = {
        "plate": "50H75528",
        "latest": {
            "scaleAudioUrl": {"url": SCALE_50H, "reachable": False},
            "troughAudioUrl": TROUGH_50H,
            "troughAudioReachable": True,
        },
        "trips": [],
        "history": [],
    }
    norm = normalize_audio_response(payload)
    assert norm["latest"]["scaleAudioUrl"] == SCALE_50H
    assert norm["latest"]["scaleAudioReachable"] is False
    md = render_audio_markdown(norm)
    assert AUDIO_UNREACHABLE_VI in md


def test_mcp_wrapper_shape_then_render() -> None:
    inner = json.loads(FakeCmsBackend().get_vehicle_audio(plate="50H75528"))
    wrapped = {
        "items": [{"type": "text", "id": "b1", "text": json.dumps(inner, ensure_ascii=False)}]
    }
    unwrapped = unwrap_mcp_text_blocks(json.dumps(wrapped))
    assert unwrapped["plate"] == "50H75528"
    plain = tool_content_to_json_str(wrapped)
    enriched = annotate_and_enrich_tool_content(plain)
    parsed = parse_audio_payload(enriched)
    assert parsed is not None
    md = finalize_staff_answer(
        "CMS không hỗ trợ audio",
        [("get_vehicle_audio", enriched)],
        user_text="link audio của xe 50H75528",
    )
    assert SCALE_50H in md
    assert "không hỗ trợ" not in md.lower()
    assert not answer_contains_api_jargon(md)


def test_follow_up_this_plate() -> None:
    prior = [
        (
            "get_vehicle_by_plate",
            json.dumps({"items": [{"id": 8681, "vehicleNumber": "50H75528"}]}),
        )
    ]
    plate = resolve_plate_from_context(
        "lấy link audio của biển số xe này",
        tool_results=prior,
    )
    assert plate == "50H75528"
    assert extract_plate_from_text("xe 89C57182") == "89C57182"


def test_404_message_vi() -> None:
    raw = json.loads(FakeCmsBackend().get_vehicle_audio(plate="99Z99999"))
    assert raw["code"] == "NOT_FOUND"
    md = render_audio_markdown(parse_audio_payload(raw) or raw)
    assert md == "Xe 99Z99999 chưa có audio."
    assert "Lỗi CMS" not in md
    assert "NOT_FOUND" not in md
    assert "HTTP" not in md


def test_finalize_rewrites_raw_cms_not_found() -> None:
    raw = FakeCmsBackend().get_vehicle_audio(plate="99Z99999")
    # Simulate old MCP error text the model echoed
    leaked = "Lỗi CMS [NOT_FOUND] (HTTP 404): Không tìm thấy audio cho biển 99Z99999"
    out = finalize_staff_answer(
        leaked,
        [("get_vehicle_audio", raw)],
        user_text="link audio của xe 99Z99999",
    )
    assert out == "Xe 99Z99999 chưa có audio."
    assert not answer_contains_api_jargon(out), answer_api_jargon_hits(out)


def test_mcp_wrapped_not_found_user_safe() -> None:
    inner = {
        "success": False,
        "code": "NOT_FOUND",
        "message": "Lỗi CMS [NOT_FOUND] (HTTP 404): Không tìm thấy audio cho biển 99Z99999",
        "data": {"messageVi": "Xe 99Z99999 chưa có audio.", "plate": "99Z99999"},
    }
    wrapped = json.dumps(
        {"items": [{"type": "text", "text": json.dumps(inner, ensure_ascii=False)}]}
    )
    out = finalize_staff_answer(
        inner["message"],
        [("get_vehicle_audio", wrapped)],
        user_text="audio xe 99Z99999",
    )
    assert out == "Xe 99Z99999 chưa có audio."
    assert "HTTP" not in out
    assert "[" not in out
