"""Lint: câu trả lời người dùng không chứa tên field API."""

from __future__ import annotations

from datetime import date

from cuong_agent.cms.answer_guard import NEED_TOOL_COUNT_VI, finalize_staff_answer
from cuong_agent.cms.answer_lint import answer_api_jargon_hits, answer_contains_api_jargon
from cuong_agent.cms.counts import build_registration_count
from cuong_agent.testing.inprocess_cms import FakeCmsBackend


def test_forbidden_patterns_detected() -> None:
    dirty = "theo ngày lịch (registerDateOnline), không theo cửa sổ CMS date= (chốt 17:23)"
    hits = answer_api_jargon_hits(dirty)
    assert "registerDateOnline" in hits
    assert "date=" in hits


def test_raw_cms_error_patterns_rejected() -> None:
    dirty = "Lỗi CMS [NOT_FOUND] (HTTP 404): Không tìm thấy audio"
    hits = answer_api_jargon_hits(dirty)
    assert any("Lỗi" in h or "CMS" in h for h in hits) or "Lỗi CMS" in dirty
    assert answer_contains_api_jargon(dirty)
    assert any("NOT_FOUND" in h or "[NOT_FOUND]" in h for h in hits)
    assert any("HTTP" in h for h in hits)


def test_count_answers_and_need_tool_are_clean() -> None:
    assert not answer_contains_api_jargon(NEED_TOOL_COUNT_VI)
    items = FakeCmsBackend()._registrations_for_date("2026-12-12")
    payload = build_registration_count(
        items, day=date(2026, 12, 12), tz_name="Asia/Ho_Chi_Minh"
    ).to_dict()
    out = finalize_staff_answer(
        "12 lượt",
        [("count_registrations", payload)],
        user_text="Hôm qua có bao nhiêu xe đăng ký?",
    )
    assert not answer_contains_api_jargon(out), answer_api_jargon_hits(out)
    assert "count_registrations" not in out
    assert "date=" not in out
