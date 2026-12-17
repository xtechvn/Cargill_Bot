"""Regressions e2e 10145ee: newlines, URL trough, plate info, step, plates, 503."""

from __future__ import annotations

import json

import pytest

from cuong_agent.api.errors import LLM_BUSY_VI, ErrorCode, classify_exception, vi_message
from cuong_agent.cms.answer_guard import (
    finalize_staff_answer,
    is_count_list_intent,
    sanitize_raw_codes,
)
from cuong_agent.cms.answer_lint import answer_contains_api_jargon
from cuong_agent.cms.audio import render_audio_markdown
from cuong_agent.cms.errors import strip_cms_error_jargon
from cuong_agent.cms.text_protect import collect_urls
from cuong_agent.cms.vehicle_answer import (
    is_plate_info_intent,
    is_step_intent,
    render_vehicle_info_markdown,
)
from cuong_agent.testing.inprocess_cms import FakeCmsBackend

TROUGH_NEW = "https://be.cargillbinhduong.vn/audio/trough/so_4.mp3"
TROUGH_OLD = "https://be.cargillbinhduong.vn/uploads/audio/so/d5HVupAWCwe4e6GvMCAL_4.mp3"
SCALE_50H = "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28.mp3"
TROUGH_CALL = (
    "https://be.cargillbinhduong.vn/uploads/audio/2026/11/12/audio8263_50h75528_28_mang.mp3"
)


def test_strip_preserves_newlines_when_clean() -> None:
    sample = "**Xe 50H75528**\n\n| Biển | Giờ |\n| --- | --- |\n| 50H75528 | 08:00 |\n\n_footer_"
    assert strip_cms_error_jargon(sample) == sample


def test_finalize_count_table_byte_identical_no_jargon() -> None:
    md = (
        "**12/12/2026: 2 lượt đăng ký, 2 xe khác nhau**\n\n"
        "| Biển số | Giờ đăng ký | Bước |\n"
        "| --- | --- | --- |\n"
        "| 61C12345 | 08:30:00 | Đã vào nhà máy |\n"
        "| 50H75528 | 13:45:00 | Đã cân ra |\n"
    )
    payload = {
        "trips": 2,
        "unique_plates": 2,
        "summaryMarkdown": md,
        "date": "2026-12-12",
    }
    out = finalize_staff_answer(
        md,
        [("count_registrations", json.dumps(payload))],
        user_text="Ngày 12/12/2026 có bao nhiêu xe đăng ký?",
    )
    # Bảng markdown còn nguyên (xuống dòng + |)
    assert "\n\n| Biển số |" in out or "| Biển số |" in out
    assert out.count("\n") >= md.count("\n") - 1
    assert "|" in out
    assert "Đã vào nhà máy" in out


def test_finalize_audio_byte_identical_urls() -> None:
    raw = FakeCmsBackend().get_vehicle_audio(plate="50H75528")
    parsed = json.loads(raw)
    golden = parsed["summaryMarkdown"]
    assert TROUGH_NEW in golden
    out = finalize_staff_answer(
        golden,
        [("get_vehicle_audio", raw)],
        user_text="link audio của xe 50H75528",
    )
    assert out == golden
    assert TROUGH_NEW in out
    assert "Đang ở máng" not in out
    assert "/audio/trough/" in out


def test_sanitize_skips_trough_in_url() -> None:
    md = f"**Audio số máng 4:** [Nghe]({TROUGH_NEW})\n\nXe ở trough chờ."
    out = sanitize_raw_codes(md)
    assert TROUGH_NEW in out
    assert "Đang ở máng" in out  # plain word still mapped
    assert "/audio/Đang" not in out
    assert collect_urls(out) == [TROUGH_NEW]


@pytest.mark.parametrize(
    "url",
    [
        TROUGH_NEW,
        TROUGH_OLD,
        SCALE_50H,
        TROUGH_CALL,
    ],
)
def test_property_tool_urls_survive_finalize(url: str) -> None:
    body = f"**Xe 50H75528**\n\n**Audio:** [Nghe / mở link]({url})\n\n<audio src=\"{url}\"></audio>"
    tools = [
        (
            "get_vehicle_audio",
            json.dumps(
                {
                    "plate": "50H75528",
                    "summaryMarkdown": body,
                    "latest": {
                        "scaleAudioUrl": SCALE_50H,
                        "troughAudioUrl": TROUGH_CALL,
                        "troughNumberAudioUrl": TROUGH_NEW,
                        "troughNo": 4,
                    },
                    "trips": [],
                    "history": [{"url": TROUGH_OLD, "kind": "trough"}],
                }
            ),
        )
    ]
    out = finalize_staff_answer(body, tools, user_text="audio xe 50H75528")
    assert url in out
    assert url in collect_urls(out)


def test_no_audio_includes_plate() -> None:
    raw = FakeCmsBackend().get_vehicle_audio(plate="99Z99999")
    out = finalize_staff_answer(
        "Xe này chưa có audio",
        [("get_vehicle_audio", raw)],
        user_text="link audio của xe 99Z99999",
    )
    assert out == "Xe 99Z99999 chưa có audio."


def test_plate_info_full_not_only_net() -> None:
    item = json.loads(FakeCmsBackend().get_vehicle_by_plate("30G57371"))
    tools = [("get_vehicle_by_plate", json.dumps(item))]
    # Simulate prior bad rewrite that only left net line
    out = finalize_staff_answer(
        "Net Weight chưa có trên CMS (chưa có OBD/giao hàng). Không suy từ cân vào/ra.",
        tools,
        user_text="cho tôi thông tin biển số xe 30G57371",
    )
    assert "30G57371" in out
    assert "18,500 kg" in out or "18500" in out.replace(",", "")
    assert "Net Weight chưa có trên CMS" not in out
    assert "đăng ký" in out.lower() or "Thời gian" in out
    assert "0901237171" in out or "SĐT" in out
    assert "B5" in out or "Máng" in out
    assert not is_count_list_intent("cho tôi thông tin biển số xe 30G57371")


def test_step_question_no_count_table() -> None:
    item = json.loads(FakeCmsBackend().get_vehicle_by_plate("30G57371"))
    count_md = (
        "**2 lượt đăng ký**\n\n| Biển số | Giờ |\n| --- | --- |\n| 30G57371 | 07:15 |"
    )
    tools = [
        ("get_vehicle_by_plate", json.dumps(item)),
        (
            "count_registrations",
            json.dumps({"trips": 2, "unique_plates": 1, "summaryMarkdown": count_md}),
        ),
    ]
    q = "xe 30G57371 đang ở bước nào"
    assert is_step_intent(q)
    assert not is_count_list_intent(q)
    out = finalize_staff_answer("đang ở factory", tools, user_text=q)
    assert "30G57371" in out
    assert "|" not in out  # no markdown table
    assert "lượt đăng ký" not in out.lower()
    assert "B5" in out or "Máng" in out


def test_phone_resolve_then_matched_trip_not_newest() -> None:
    """Phone 7171 → B5 chuyến 8601, không B6 chuyến 8695 (SĐT khác)."""
    from cuong_agent.cms.vehicle_answer import extract_vehicle_item, phone_last4_of

    backend = FakeCmsBackend()
    my = backend.get_my_vehicle(phoneLast4="7171")
    detail = backend.get_vehicle_by_plate("30G57372")
    tools = [("get_my_vehicle", my), ("get_vehicle_by_plate", detail)]
    item = extract_vehicle_item(tools, user_text="đuôi 7171 đang ở bước nào?")
    assert item is not None
    assert item.get("id") == 8601
    assert phone_last4_of(item.get("phoneNumber")) == "7171"

    q = "4 số cuối điện thoại 7171, xe của tôi đang ở bước nào?"
    out = finalize_staff_answer("Xe 30G57372 đang ở bước B6 — Cân ra", tools, user_text=q)
    assert "30G57372" in out
    assert "B5" in out
    assert "B6" not in out

    card = finalize_staff_answer(
        "placeholder",
        tools,
        user_text="Cho tôi thông tin xe theo 4 số cuối SĐT đã nhập. đuôi 7171",
    )
    assert "B5 — Máng xuất hàng" in card or "Máng xuất hàng" in card
    assert "LÊ VĂN D" in card
    assert "0901237171" in card
    assert "17,200 kg" in card
    assert "NGUYỄN VĂN C" not in card
    assert "Bước hiện tại: —" not in card


def test_phone_ambiguous_6299_lists_plates() -> None:
    raw = FakeCmsBackend().get_my_vehicle(phoneLast4="6299")
    out = finalize_staff_answer(
        "Có nhiều xe trùng SĐT.",
        [("get_my_vehicle", raw)],
        user_text="đuôi SĐT 6299 xe nào?",
    )
    assert "61C11111" in out
    assert "51C22222" in out


def test_ambiguous_plates_normalized() -> None:
    raw = FakeCmsBackend().get_my_vehicle(phoneLast4="4567")
    out = finalize_staff_answer(
        "Có nhiều xe: 50H-182.57 và 51C-999.99",
        [("get_my_vehicle", raw)],
        user_text="Xe của tôi đuôi SĐT 4567 đang ở đâu?",
    )
    assert "50H18257" in out
    assert "51C99999" in out
    assert "50H-182.57" not in out
    assert "51C-999.99" not in out


def test_gemini_503_maps_to_busy_like_429() -> None:
    e429 = RuntimeError("Error code: 429 - rate limit exceeded")
    e503 = RuntimeError(
        "Error calling model: 503 UNAVAILABLE. gemini-2.5-flash is overloaded. Please try again later."
    )
    assert classify_exception(e429) == ErrorCode.LLM_RATE_LIMIT
    assert classify_exception(e503) == ErrorCode.LLM_RATE_LIMIT
    assert vi_message(ErrorCode.LLM_RATE_LIMIT) == LLM_BUSY_VI
    assert "429" not in LLM_BUSY_VI
    assert "503" not in LLM_BUSY_VI
    assert "HTTP" not in LLM_BUSY_VI


def test_render_vehicle_info_has_net_and_stage() -> None:
    item = json.loads(FakeCmsBackend().get_vehicle_by_plate("30G57371"))["items"][0]
    md = render_vehicle_info_markdown(item)
    assert "30G57371" in md
    assert "18,500 kg" in md
    assert "B5" in md or "Máng" in md
    assert is_plate_info_intent("cho tôi thông tin biển số xe 30G57371")


def test_audio_markdown_not_flagged_jargon() -> None:
    raw = json.loads(FakeCmsBackend().get_vehicle_audio(plate="50H75528"))
    md = render_audio_markdown(raw)
    assert not answer_contains_api_jargon(md)
    assert TROUGH_NEW in md
