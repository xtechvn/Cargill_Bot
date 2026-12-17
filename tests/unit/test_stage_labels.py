"""Nhãn bước luồng tiếng Việt + không lộ mã English."""

from __future__ import annotations

from cuong_agent.cms.stages import (
    annotate_stages,
    annotate_tool_content,
    answer_contains_raw_stage_code,
    stage_label,
)
from cuong_agent.config import default_system_prompt
from cuong_agent.modes import ChatMode, system_prompt_for_mode


def test_stage_label_factory() -> None:
    assert stage_label("factory") == "Đã vào nhà máy"
    assert stage_label("weighed_in") == "Đã cân vào"


def test_annotate_flow_stage_label() -> None:
    out = annotate_stages({"flowStage": "factory", "flowStageLabel": "stage=factory"})
    assert out["flowStageLabel"] == "Đã vào nhà máy"


def test_annotate_counts() -> None:
    out = annotate_stages({"registered": 10, "factory": 8, "processing": 12})
    assert out["labels"]["factory"] == "Đã vào nhà máy"


def test_annotate_tool_json_string() -> None:
    raw = '{"items":[{"flowStage":"call_scale"}]}'
    text = annotate_tool_content(raw)
    assert "Đã gọi cân" in text


def test_answer_rejects_raw_codes() -> None:
    assert answer_contains_raw_stage_code("Xe đang ở bước factory")
    assert not answer_contains_raw_stage_code("Xe đang ở bước Đã vào nhà máy")


def test_system_prompt_has_vietnamese_labels() -> None:
    prompt = default_system_prompt()
    assert "Đã vào nhà máy" in prompt
    assert "không in mã tiếng Anh" in prompt.lower() or "không in mã" in prompt
    driver = system_prompt_for_mode(ChatMode.DRIVER)
    assert "Đã vào nhà máy" in driver
