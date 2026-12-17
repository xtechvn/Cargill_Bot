"""E2E graph với fake LLM + in-process fleet — không mạng."""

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


@pytest.fixture
def audit_path(tmp_path: Path) -> Path:
    return tmp_path / "audit.jsonl"


@pytest.mark.asyncio
async def test_list_vehicles_read_no_interrupt(audit_path: Path) -> None:
    registry, _repo = build_fleet_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call("list_vehicles", {"limit": 10}),
            "Đây là danh sách xe hiện có trong nhà máy.",
        ]
    )
    graph = build_agent_graph(model, registry, AuditLogger(audit_path), build_memory_checkpointer())
    result = await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Liệt kê xe")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config={"configurable": {"thread_id": "t-read"}},
    )
    msgs = result["messages"]
    assert any(isinstance(m, ToolMessage) for m in msgs)
    assert any(isinstance(m, AIMessage) and m.content for m in msgs)
    state = graph.get_state({"configurable": {"thread_id": "t-read"}})
    assert not (getattr(state, "tasks", None) or [])


@pytest.mark.asyncio
async def test_create_vehicle_requires_approval(audit_path: Path) -> None:
    registry, _repo = build_fleet_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call(
                "create_vehicle",
                {
                    "plate_number": "51C-99999",
                    "vehicle_type": "xe tải",
                    "capacity_tons": 12.0,
                },
                call_id="c1",
            ),
            "Đã tạo xe thành công.",
        ]
    )
    graph = build_agent_graph(model, registry, AuditLogger(audit_path), build_memory_checkpointer())
    config = {"configurable": {"thread_id": "t-write"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Thêm xe mới")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config=config,
    )
    state = graph.get_state(config)
    assert state.tasks
    interrupt_val = state.tasks[0].interrupts[0].value
    assert interrupt_val["type"] == "approval_required"
    pending = interrupt_val["pending_writes"][0]
    assert pending["tool_name"] == "create_vehicle"

    result = await graph.ainvoke(
        Command(resume={"decisions": [{"kind": "approve", "request_id": pending["request_id"]}]}),
        config=config,
    )
    tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert tool_msgs
    payload = json.loads(str(tool_msgs[-1].content))
    assert payload.get("plate_number") == "51C-99999"

    events = AuditLogger(audit_path).replay("t-write")
    decisions = {e.decision for e in events}
    assert "pending" in decisions
    assert "approved" in decisions
    assert "executed" in decisions


@pytest.mark.asyncio
async def test_reject_prevents_write_execution(audit_path: Path) -> None:
    registry, _repo = build_fleet_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call(
                "create_trip",
                {
                    "vehicle_id": 1,
                    "driver_id": 1,
                    "destination": "Không giao",
                },
                call_id="c2",
            ),
            "Đã hủy theo yêu cầu.",
        ]
    )
    graph = build_agent_graph(model, registry, AuditLogger(audit_path), build_memory_checkpointer())
    config = {"configurable": {"thread_id": "t-reject"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Tạo chuyến")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config=config,
    )
    state = graph.get_state(config)
    pending = state.tasks[0].interrupts[0].value["pending_writes"][0]
    result = await graph.ainvoke(
        Command(
            resume={
                "decisions": [
                    {
                        "kind": "reject",
                        "request_id": pending["request_id"],
                        "reason": "Không cần",
                    }
                ]
            }
        ),
        config=config,
    )
    tool_msgs = [m for m in result["messages"] if isinstance(m, ToolMessage)]
    assert any("rejected" in str(m.content) for m in tool_msgs)
    events = AuditLogger(audit_path).replay("t-reject")
    assert any(e.decision == "rejected" for e in events)
    assert not any(e.decision == "executed" and e.tool_name == "create_trip" for e in events)


@pytest.mark.asyncio
async def test_write_never_runs_without_approval_invariant(audit_path: Path) -> None:
    registry, _repo = build_fleet_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call(
                "create_vehicle",
                {"plate_number": "X", "vehicle_type": "xe tải", "capacity_tons": 1},
                call_id="c3",
            ),
        ]
    )
    audit = AuditLogger(audit_path)
    graph = build_agent_graph(model, registry, audit, build_memory_checkpointer())
    config = {"configurable": {"thread_id": "t-inv"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Tạo xe")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config=config,
    )
    events = audit.replay("t-inv")
    assert any(e.decision == "pending" for e in events)
    assert not any(e.decision == "executed" for e in events)
