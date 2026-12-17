"""App lifespan must open Mongo successfully (mongod 8 rejects unique _id index)."""

from __future__ import annotations

import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

pytest.importorskip("motor")
pytest.importorskip("pymongo")

MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://127.0.0.1:27017")
DB_NAME = f"cargill_lifespan_{uuid.uuid4().hex[:8]}"


def _mongo_up() -> bool:
    try:
        from pymongo import MongoClient

        MongoClient(MONGODB_URI, serverSelectionTimeoutMS=800).admin.command("ping")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _mongo_up(), reason="mongod not available")


@pytest.mark.asyncio
async def test_create_app_lifespan_with_mongodb_uri(tmp_path) -> None:
    """Regression: MongoNonceStore must not create unique=_id (mongod 8.0.16)."""
    from langchain_core.messages import AIMessage
    from pydantic import SecretStr

    from cuong_agent.api.app import create_app
    from cuong_agent.config import Settings
    from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
    from cuong_agent.modes import ChatMode
    from cuong_agent.persistence.audit import AuditLogger
    from cuong_agent.persistence.checkpointer import build_memory_checkpointer
    from cuong_agent.testing.fake_llm import ScriptedChatModel
    from cuong_agent.testing.inprocess_cms import build_cms_registry

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        mongodb_uri=MONGODB_URI,
        mongodb_db=DB_NAME,
        chat_mode="staff",
        chatbot_dev_login=True,
        chatbot_session_secret=SecretStr("test-session-secret-0123456789abcdef"),
        enable_write_tools=False,
    )
    registry, _ = build_cms_registry()
    model = ScriptedChatModel(scripts=[AIMessage(content="Xin chào")])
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
    # conversation_repo=None → lifespan opens Mongo itself (the failing path)
    app = create_app(runtime=runtime, settings=settings, conversation_repo=None)

    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        r = await client.get("/api/health")
        assert r.status_code == 200
        r2 = await client.get("/auth/me")
        assert r2.status_code == 200
        # Create + first message path uses Mongo repo from lifespan
        r3 = await client.post("/api/conversations", json={"mode": "staff"})
        assert r3.status_code == 200, r3.text
        cid = r3.json()["id"]
        r4 = await client.post(
            "/api/chat",
            json={"message": "Xe 30G57371 đang ở đâu?", "conversation_id": cid},
        )
        assert r4.status_code == 200, r4.text

    # cleanup
    from pymongo import MongoClient

    MongoClient(MONGODB_URI).drop_database(DB_NAME)
