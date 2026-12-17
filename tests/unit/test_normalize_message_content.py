"""Regression: Gemini list-of-blocks content → plain text, no thought_signature."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import SecretStr

from cuong_agent.api.app import create_app
from cuong_agent.api.schemas import ChatReply
from cuong_agent.api.serialize import message_to_reply, messages_to_replies
from cuong_agent.config import Settings
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.messages_text import normalize_message_content
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel
from cuong_agent.testing.inprocess_cms import build_cms_registry

FIXTURE = Path(__file__).parent / "fixtures" / "gemini_list_content.json"
SCREENSHOT = Path(__file__).parent / "fixtures" / "gemini_screenshot_leak.json"


def test_normalize_joins_text_drops_signature() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    text = normalize_message_content(raw["content"])
    assert text == "Xe 30G57371 đang ở bước factory."
    assert "thought_signature" not in text
    assert "sig_should_never_leak" not in text
    assert "[{" not in text
    assert "thinking" not in text.lower()


def test_golden_screenshot_payload() -> None:
    raw = json.loads(SCREENSHOT.read_text(encoding="utf-8"))
    text = normalize_message_content(raw["content"])
    assert text == raw["expected_text"]
    assert "signature" not in text.lower()
    assert "extras" not in text.lower()
    assert "'type':" not in text
    reply = ChatReply(role="assistant", text=raw["content"])
    assert reply.text == raw["expected_text"]


def test_serialize_message_no_repr_leak() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    msg = AIMessage(content=raw["content"])
    reply = message_to_reply(msg)
    assert reply.text == "Xe 30G57371 đang ở bước factory."
    dumped = reply.model_dump()
    assert "thought_signature" not in dumped["text"]
    assert "sig_should_never_leak" not in json.dumps(dumped)


def test_api_chat_content_plain_text(tmp_path: Path) -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    registry, _ = build_cms_registry()
    model = ScriptedChatModel(scripts=[AIMessage(content=raw["content"])], stream_tokens=False)
    settings = Settings(enable_write_tools=False, admin_token=SecretStr("x"))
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
    res = client.post("/api/chat", json={"message": "xe 30G57371", "thread_id": "norm-1"})
    assert res.status_code == 200
    body = res.json()
    assistant = [m for m in body["messages"] if m["role"] == "assistant"]
    assert assistant
    content = assistant[-1]["text"]
    assert content == "Xe 30G57371 đang ở bước Đã vào nhà máy."
    assert "sig_should_never_leak" not in content
    assert "thought_signature" not in content
    assert not content.startswith("[")


def test_history_replays_normalized(tmp_path: Path) -> None:
    """Lịch sử lưu block list vẫn trả plain text qua /api/chat/history."""
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    shot = json.loads(SCREENSHOT.read_text(encoding="utf-8"))
    msgs = [
        HumanMessage(content="xin chao"),
        AIMessage(content=raw["content"]),
        HumanMessage(content="tiep"),
        AIMessage(content=shot["content"]),
    ]
    replies = messages_to_replies(msgs)
    assert len(replies) == 4
    assert replies[1].text == "Xe 30G57371 đang ở bước factory."
    assert replies[3].text == shot["expected_text"]
    blob = json.dumps([r.model_dump() for r in replies])
    assert "sig_" not in blob
    assert "thought_signature" not in blob
    assert "'type':" not in blob
