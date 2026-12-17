"""Frontend contract: stream steps, error banner, Stop, no write checkbox."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from cuong_agent.api.app import create_app
from cuong_agent.config import Settings
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_cms import build_cms_registry

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "frontend" / "assets" / "app.js"
HTML = ROOT / "frontend" / "index.html"
CSS = ROOT / "frontend" / "assets" / "app.css"


def test_frontend_sources_have_ux_contracts() -> None:
    js = JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")
    assert "finally" in js
    assert "errorBanner" in js or "error-banner" in html
    assert "btnStop" in js
    assert "step-live" in js
    assert "step-summary" in js
    assert "Asia/Ho_Chi_Minh" in js
    assert "/api/chat/stream" in js
    assert "DOMPurify" in js or "purify" in html
    assert 'aria-label="Hội thoại mới"' in html
    assert "Tự duyệt ghi" not in html
    assert "prefers-color-scheme" in css
    assert "--ink: #1f2937" in css
    assert ".composer-hint { display: none; }" in css or "composer-hint { display: none" in css
    assert "aria-live" in html
    assert "ResizeObserver" in js
    assert "scroll-padding-bottom" in css or "--composer-h" in css
    assert "chỉ cần một" in html or "hoặc 4 số" in html


def test_ui_stream_indicator_and_steps(tmp_path: Path) -> None:
    registry, _ = build_cms_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="p1"),
            "Xe **30G57371** đang ở bước Đang phân loại.",
        ]
    )
    settings = Settings(enable_write_tools=False, chat_timeout_s=30)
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
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "cho toi thong tin bien so xe 30G57371", "thread_id": "ui-1"},
    ) as res:
        body = "".join(res.iter_text())
    assert body.count("Đang hiểu câu hỏi") == 1
    assert "Đang tra cứu" in body
    assert body.count("Đang tổng hợp câu trả lời") <= 1


def test_mode_hides_writes_and_suggests_prompts(tmp_path: Path) -> None:
    registry, _ = build_cms_registry()
    model = ScriptedChatModel(scripts=[AIMessage(content="ok")])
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
    mode = client.get("/api/mode").json()
    assert mode["enable_write_tools"] is False
    assert "Tra cứu biển số xe" in mode["suggested_prompts"]
    hist = client.get("/api/chat/history", params={"thread_id": "empty"}).json()
    assert hist["messages"] == []
