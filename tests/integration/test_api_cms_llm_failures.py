"""CMS 401/500/timeout + LLM 429/timeout → JSON lỗi tiếng Việt."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cuong_agent.api.app import create_app
from cuong_agent.config import Settings
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel
from cuong_agent.testing.inprocess_cms import FakeCmsBackend, build_cms_registry


class _FailingModel(ScriptedChatModel):
    def __init__(self, exc: Exception) -> None:
        super().__init__(scripts=[])
        self._exc = exc

    async def _agenerate(self, *a: object, **k: object) -> object:  # type: ignore[override]
        raise self._exc


def _client(tmp_path: Path, model: ScriptedChatModel) -> TestClient:
    registry, _ = build_cms_registry()
    settings = Settings(enable_write_tools=False, chat_timeout_s=5, llm_timeout_s=2)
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
    return TestClient(create_app(runtime=rt, settings=settings))


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (TimeoutError("LLM timed out"), "LLM_TIMEOUT"),
        (RuntimeError("Error code: 429 - rate limit"), "LLM_RATE_LIMIT"),
        (RuntimeError("Error code: 400 INVALID_ARGUMENT"), "LLM_ERROR"),
    ],
)
def test_llm_failures_map(tmp_path: Path, exc: Exception, code: str) -> None:
    client = _client(tmp_path, _FailingModel(exc))
    res = client.post("/api/chat", json={"message": "hi", "thread_id": f"t-{code}"})
    assert res.status_code in {500, 429, 504}
    body = res.json()
    assert body["success"] is False
    assert body["code"] == code
    assert body["message"]
    assert "sk-" not in body.get("detail", "")


def test_cms_tool_error_does_not_500(tmp_path: Path) -> None:
    """Tool trả JSON error — graph vẫn hoàn tất (không bare 500)."""
    backend = FakeCmsBackend()

    def boom(**kwargs: object) -> str:
        return '{"error": "cms_http_500", "message": "CMS down"}'

    backend.get_vehicle_by_plate = boom  # type: ignore[method-assign]
    registry, _ = build_cms_registry(backend=backend)
    model = ScriptedChatModel(
        scripts=[
            {
                "content": "",
                "tool_calls": [
                    {
                        "name": "get_vehicle_by_plate",
                        "args": {"plate": "X"},
                        "id": "1",
                        "type": "tool_call",
                    }
                ],
            },
            "Xin lỗi, CMS đang lỗi.",
        ]
    )
    settings = Settings(enable_write_tools=False)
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
    res = client.post("/api/chat", json={"message": "xe X", "thread_id": "cms-err"})
    assert res.status_code == 200
