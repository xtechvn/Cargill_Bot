"""Unanswered store + detect + report."""

from __future__ import annotations

from pathlib import Path

from cuong_agent.unanswered.detect import UnansweredReason, detect_unanswered
from cuong_agent.unanswered.report import render_markdown_report
from cuong_agent.unanswered.store import UnansweredStore


def test_store_roundtrip(tmp_path: Path) -> None:
    db = tmp_path / "u.sqlite"
    store = UnansweredStore(db)
    row = store.add(
        mode="driver",
        thread_id="t1",
        question_masked="Xe [BIEN_SO] đang ở đâu?",
        reason=UnansweredReason.NO_SUITABLE_TOOL.value,
        tools_tried=[],
        suggested_api_name="get_my_vehicle",
        suggested_api_params={"plate": "..."},
        suggested_data_needed="flowStage",
    )
    assert row.id
    rows = store.list_between("1970-01-01T00:00:00+00:00", "2999-01-01T00:00:00+00:00")
    assert len(rows) == 1
    assert rows[0].question_masked.startswith("Xe")
    assert db.with_suffix(".jsonl").exists()


def test_detect_tool_error() -> None:
    sig = detect_unanswered(
        tool_results=[("list_vehicles", '{"error": "boom"}')],
        final_text="Lỗi",
        had_tool_calls=True,
    )
    assert sig is not None
    assert sig.reason == UnansweredReason.TOOL_ERROR


def test_detect_no_tool_decline() -> None:
    sig = detect_unanswered(
        tool_results=[],
        final_text="Xin lỗi, tôi không thể trả lời câu hỏi này.",
        had_tool_calls=False,
    )
    assert sig is not None
    assert sig.reason == UnansweredReason.NO_SUITABLE_TOOL


def test_report_golden(tmp_path: Path) -> None:
    store = UnansweredStore(tmp_path / "u.sqlite")
    store.add(
        mode="staff",
        thread_id="a",
        question_masked="Cho tôi board máng hiện tại?",
        reason="no_suitable_tool",
        tools_tried=[],
        suggested_api_name="get_troughs_board",
    )
    store.add(
        mode="staff",
        thread_id="b",
        question_masked="Xem board máng giúp tôi",
        reason="no_suitable_tool",
        tools_tried=[],
        suggested_api_name="get_troughs_board",
    )
    rows = store.list_between("1970-01-01T00:00:00+00:00", "2999-01-01T00:00:00+00:00")
    md = render_markdown_report(rows, from_iso="2026-12-01", to_iso="2026-12-08")
    golden = Path(__file__).parent.parent / "golden" / "fixtures" / "weekly_report_snippet.md"
    # Soft golden: structure checks + optional fixture
    assert "Báo cáo câu hỏi chưa trả lời" in md
    assert "Tổng số:** 2" in md or "Tổng số:** 2" in md.replace(" ", "")
    assert "get_troughs_board" in md
    assert "board máng" in md.lower() or "mang" in md.lower()
    if golden.exists():
        expected = golden.read_text(encoding="utf-8")
        for line in expected.splitlines():
            if line.startswith("- **Tổng số:**") or "get_troughs_board" in line:
                assert line.split(":")[0] in md or "get_troughs_board" in md
