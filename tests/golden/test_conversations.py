"""Golden-output cho hội thoại fleets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from cuong_agent.graph.builder import build_agent_graph
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_fleet import build_fleet_registry

GOLDEN_DIR = Path(__file__).parent / "fixtures"


@pytest.mark.asyncio
async def test_golden_search_then_summarize(tmp_path: Path) -> None:
    registry, _repo = build_fleet_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call("search_vehicles", {"query": "container", "limit": 5}, call_id="s1"),
            "Tìm thấy xe container đang bảo dưỡng.",
        ]
    )
    graph = build_agent_graph(
        model, registry, AuditLogger(tmp_path / "a.jsonl"), build_memory_checkpointer()
    )
    result = await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Tìm xe container")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config={"configurable": {"thread_id": "golden-search"}},
    )
    roles = []
    for m in result["messages"]:
        if isinstance(m, HumanMessage):
            roles.append("human")
        elif isinstance(m, AIMessage) and m.tool_calls:
            roles.append("ai_tools")
        elif isinstance(m, AIMessage):
            roles.append("ai")
        elif isinstance(m, ToolMessage):
            roles.append("tool")
    expected = json.loads((GOLDEN_DIR / "search_flow.json").read_text(encoding="utf-8"))
    assert roles == expected["message_roles"]
    assert "container" in str(result["messages"][-1].content).lower()


@pytest.mark.asyncio
async def test_golden_approve_create(tmp_path: Path) -> None:
    registry, _repo = build_fleet_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call(
                "create_vehicle",
                {
                    "plate_number": "51C-88888",
                    "vehicle_type": "xe tải",
                    "capacity_tons": 8.0,
                },
                call_id="g1",
            ),
            "Đã thêm xe 51C88888 vào đội xe nhà máy.",
        ]
    )
    graph = build_agent_graph(
        model, registry, AuditLogger(tmp_path / "a.jsonl"), build_memory_checkpointer()
    )
    config = {"configurable": {"thread_id": "golden-create"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Thêm xe 51C-88888")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config=config,
    )
    pending = graph.get_state(config).tasks[0].interrupts[0].value["pending_writes"][0]
    result = await graph.ainvoke(
        Command(resume={"decisions": [{"kind": "approve", "request_id": pending["request_id"]}]}),
        config=config,
    )
    final = str(result["messages"][-1].content)
    expected = json.loads((GOLDEN_DIR / "create_approved.json").read_text(encoding="utf-8"))
    for needle in expected["final_contains"]:
        assert needle in final
