"""Write CMS tools không chạy khi thiếu approval."""

from __future__ import annotations

from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage
from langgraph.types import Command

from cuong_agent.graph.builder import build_agent_graph
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_cms import build_cms_registry


@pytest.mark.asyncio
async def test_cms_write_blocked_until_approval(tmp_path: Path) -> None:
    registry, backend = build_cms_registry(enable_write_tools=True)
    model = ScriptedChatModel(
        scripts=[
            tool_call(
                "update_vehicle_status",
                {"vehicle_id": 1234, "type": 1, "status": 0, "note": "Đến NM"},
                call_id="w1",
            ),
            "Đã cập nhật trạng thái xe.",
        ]
    )
    audit = AuditLogger(tmp_path / "audit.jsonl")
    graph = build_agent_graph(model, registry, audit, build_memory_checkpointer())
    config = {"configurable": {"thread_id": "cms-write"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Chuyển xe 61C-12345 sang đã đến NM")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config=config,
    )
    assert backend.writes == []
    events = audit.replay("cms-write")
    assert any(e.decision == "pending" for e in events)
    assert not any(e.decision == "executed" for e in events)

    pending = graph.get_state(config).tasks[0].interrupts[0].value["pending_writes"][0]
    assert pending["tool_name"] == "update_vehicle_status"

    await graph.ainvoke(
        Command(resume={"decisions": [{"kind": "approve", "request_id": pending["request_id"]}]}),
        config=config,
    )
    assert len(backend.writes) == 1
    assert backend.writes[0][0] == "update_vehicle_status"
    assert any(e.decision == "executed" for e in audit.replay("cms-write"))


@pytest.mark.asyncio
async def test_cms_register_reject_no_write(tmp_path: Path) -> None:
    registry, backend = build_cms_registry(enable_write_tools=True)
    model = ScriptedChatModel(
        scripts=[
            tool_call(
                "register_vehicle",
                {"plateNumber": "61C99999", "queueNumber": 7},
                call_id="r1",
            ),
            "Đã hủy đăng ký.",
        ]
    )
    graph = build_agent_graph(
        model, registry, AuditLogger(tmp_path / "a.jsonl"), build_memory_checkpointer()
    )
    config = {"configurable": {"thread_id": "cms-rej"}}
    await graph.ainvoke(
        {
            "messages": [HumanMessage(content="Đăng ký xe 61C99999 STT 7")],
            "auto_approve": False,
            "thread_actor": "tester",
        },
        config=config,
    )
    pending = graph.get_state(config).tasks[0].interrupts[0].value["pending_writes"][0]
    await graph.ainvoke(
        Command(
            resume={
                "decisions": [
                    {"kind": "reject", "request_id": pending["request_id"], "reason": "Sai STT"}
                ]
            }
        ),
        config=config,
    )
    assert backend.writes == []
