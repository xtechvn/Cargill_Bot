"""Integration /api/chat + /api/chat/stream với fake LLM/CMS."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from cuong_agent.api.app import create_app
from cuong_agent.config import Settings
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_cms import build_cms_registry


def _runtime(
    tmp_path: Path,
    scripts: list[object],
    *,
    mode: ChatMode = ChatMode.STAFF,
) -> AgentRuntime:
    registry, _ = build_cms_registry(mode=mode, enable_write_tools=False)
    model = ScriptedChatModel(scripts=scripts)
    audit = AuditLogger(tmp_path / "a.jsonl")
    graph = build_agent_graph(
        model,
        registry,
        audit,
        build_memory_checkpointer(),
        chat_mode=mode,
    )
    settings = Settings(
        chat_mode=mode.value,
        enable_write_tools=False,
        chat_timeout_s=30,
        llm_timeout_s=10,
        admin_token=SecretStr("x"),
    )
    return AgentRuntime(
        graph=graph,
        registry=registry,
        audit=audit,
        settings=settings,
        chat_mode=mode,
    )


def test_chat_success_plate(tmp_path: Path) -> None:
    rt = _runtime(
        tmp_path,
        [
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="c1"),
            "Xe 30G57371 đang ở bước processing.",
        ],
    )
    client = TestClient(create_app(runtime=rt, settings=rt.settings))
    res = client.post(
        "/api/chat",
        json={"message": "cho toi thong tin bien so xe 30G57371", "thread_id": "t1"},
    )
    assert res.status_code == 200
    data = res.json()
    assert any("30G57371" in (m.get("text") or "") for m in data["messages"])


def test_chat_llm_error_structured(tmp_path: Path) -> None:
    class Boom(ScriptedChatModel):
        async def _agenerate(self, *a: object, **k: object) -> object:  # type: ignore[override]
            raise RuntimeError("INVALID_ARGUMENT: thought_signature missing")

    registry, _ = build_cms_registry()
    model = Boom(scripts=[])
    settings = Settings(chat_timeout_s=30, enable_write_tools=False)
    graph = build_agent_graph(
        model, registry, AuditLogger(tmp_path / "a.jsonl"), build_memory_checkpointer()
    )
    rt = AgentRuntime(
        graph=graph,
        registry=registry,
        audit=AuditLogger(tmp_path / "b.jsonl"),
        settings=settings,
        chat_mode=ChatMode.STAFF,
    )
    client = TestClient(create_app(runtime=rt, settings=settings))
    res = client.post("/api/chat", json={"message": "xin chao", "thread_id": "t-err"})
    assert res.status_code == 500
    body = res.json()
    assert body["success"] is False
    assert body["code"] == "LLM_ERROR"
    assert "request_id" in body
    assert "Mô hình AI" in body["message"]
    assert "AIza" not in json.dumps(body)


def test_chat_stream_steps(tmp_path: Path) -> None:
    rt = _runtime(
        tmp_path,
        [
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="c1"),
            "Xe đang ở factory.",
        ],
    )
    client = TestClient(create_app(runtime=rt, settings=rt.settings))
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "xe 30G57371", "thread_id": "t-stream"},
    ) as res:
        assert res.status_code == 200
        text = "".join(res.iter_text())
    assert "Đang hiểu câu hỏi" in text
    assert "get_vehicle_by_plate" in text
    assert '"type": "done"' in text or '"type":"done"' in text


def test_unknown_plate_still_200(tmp_path: Path) -> None:
    """CMS trả found=false - agent vẫn trả lời, không 500."""
    rt = _runtime(
        tmp_path,
        [
            tool_call("get_vehicle_by_plate", {"plate": "99Z00000"}, call_id="c1"),
            "Không tìm thấy xe 99Z00000.",
        ],
    )
    client = TestClient(create_app(runtime=rt, settings=rt.settings))
    res = client.post(
        "/api/chat",
        json={"message": "xe 99Z00000", "thread_id": "t-miss"},
    )
    assert res.status_code == 200


def test_trough_weights_registered_for_staff(tmp_path: Path) -> None:
    rt = _runtime(tmp_path, [AIMessage(content="ok")])
    names = {t["name"] for t in rt.registry.as_openai_tools()}
    assert "get_trough_weights" in names
    assert "get_vehicle_weights" in names
    assert "get_vehicle_audio" in names
    assert "count_registrations" in names
    assert len(names) == 16
