"""On stream LLM failure: persist user + busy message; emit stream_reset."""

from __future__ import annotations

import json

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from cuong_agent.api.app import create_app
from cuong_agent.api.errors import LLM_BUSY_VI
from cuong_agent.config import Settings
from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel
from cuong_agent.testing.inprocess_cms import build_cms_registry


class BoomStream(ScriptedChatModel):
    async def _astream(self, *a: object, **k: object):  # type: ignore[override]
        raise RuntimeError("429 RESOURCE_EXHAUSTED: rate limit")
        yield  # pragma: no cover

    async def _agenerate(self, *a: object, **k: object) -> object:  # type: ignore[override]
        raise RuntimeError("429 RESOURCE_EXHAUSTED: rate limit")


@pytest.mark.asyncio
async def test_stream_error_persists_and_resets(tmp_path) -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        chat_mode="staff",
        chatbot_session_secret=SecretStr("test-session-secret-0123456789abcdef"),
        enable_write_tools=False,
        chat_timeout_s=30,
    )
    registry, _ = build_cms_registry()
    model = BoomStream(scripts=[])
    audit = AuditLogger(tmp_path / "a.jsonl")
    graph = build_agent_graph(
        model, registry, audit, build_memory_checkpointer(), chat_mode=ChatMode.STAFF
    )
    runtime = AgentRuntime(
        graph=graph,
        registry=registry,
        audit=audit,
        settings=settings,
        chat_mode=ChatMode.STAFF,
    )
    repo = MemoryConversationRepository()
    app = create_app(runtime=runtime, settings=settings, conversation_repo=repo)

    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        created = await client.post("/api/conversations", json={"mode": "staff"})
        cid = created.json()["id"]
        async with client.stream(
            "POST",
            "/api/chat/stream",
            json={"message": "hôm nay bao nhiêu xe?", "conversation_id": cid},
        ) as res:
            assert res.status_code == 200
            body = ""
            async for chunk in res.aiter_text():
                body += chunk
        events = []
        for part in body.split("\n\n"):
            line = "".join(
                ln[5:].strip() for ln in part.split("\n") if ln.startswith("data:")
            )
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        types = [e.get("type") for e in events]
        assert "stream_reset" in types
        assert "error" in types
        msgs = [e for e in events if e.get("type") == "message"]
        assert any(LLM_BUSY_VI in (m.get("text") or "") for m in msgs)

        listed, _ = await repo.list_messages(
            conversation_id=cid, owner_id="local-staff"
        )
        assert len(listed) >= 2
        assert listed[0].role == "user"
        assert listed[-1].role == "assistant"
        assert "bận" in listed[-1].text.lower() or "thử lại" in listed[-1].text.lower()
        conv = await repo.get_conversation(cid, owner_id="local-staff")
        assert conv is not None
        assert conv.message_count >= 2
        assert conv.title != "Hội thoại mới" or "xe" in conv.title.lower()
