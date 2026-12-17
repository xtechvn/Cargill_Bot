"""Golden: câu trả lời staff không chứa mã bước English."""

from __future__ import annotations

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from cuong_agent.cms.stages import answer_contains_raw_stage_code
from cuong_agent.graph.builder import build_agent_graph
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_cms import build_cms_registry


@pytest.mark.asyncio
async def test_golden_plate_answer_uses_vietnamese_stage(tmp_path: Path) -> None:
    registry, _ = build_cms_registry()

    def answer(messages: list[object]) -> AIMessage:
        tool_blob = ""
        for m in messages:
            if isinstance(m, ToolMessage):
                tool_blob = str(m.content)
        assert "flowStageLabel" in tool_blob
        assert "máng" in tool_blob.lower() or "B5" in tool_blob
        return AIMessage(content="Xe 30G57371 đang ở bước **B5 — Máng xuất hàng**.")

    model = ScriptedChatModel(
        scripts=[
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="g1"),
            answer,
        ]
    )
    graph = build_agent_graph(
        model, registry, AuditLogger(tmp_path / "a.jsonl"), build_memory_checkpointer()
    )
    result = await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Xe 30G57371 đang ở bước nào?")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config={"configurable": {"thread_id": "golden-stage"}},
    )
    final = str(result["messages"][-1].content)
    assert "30G57371" in final
    assert "B5" in final or "Máng" in final
    assert "|" not in final  # step answer must not append count/info table
    assert not answer_contains_raw_stage_code(final)
    for code in ("factory", "processing", "registered", "weighed_in", "trough"):
        assert code not in final.lower() or "B5" in final
