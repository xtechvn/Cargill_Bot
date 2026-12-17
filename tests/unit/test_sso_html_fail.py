"""Browser SSO failure returns HTML, not raw JSON detail."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from cuong_agent.api.app import create_app
from cuong_agent.auth.nonces import MemoryNonceStore
from cuong_agent.auth.sso import GOLDEN_SSO_SECRET, GOLDEN_SSO_TOKEN
from cuong_agent.config import Settings
from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel
from cuong_agent.testing.inprocess_cms import build_cms_registry


@pytest.fixture
def app(tmp_path):
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        chat_mode="staff",
        chatbot_sso_secret=SecretStr(GOLDEN_SSO_SECRET),
        chatbot_session_secret=SecretStr("test-session-secret-0123456789abcdef"),
        cms_base_url="http://cms.example",
        enable_write_tools=False,
    )
    registry, _ = build_cms_registry()
    model = ScriptedChatModel(scripts=[AIMessage(content="ok")])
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
    return create_app(
        runtime=runtime,
        settings=settings,
        conversation_repo=MemoryConversationRepository(),
        nonce_store=MemoryNonceStore(),
    )


@pytest.mark.asyncio
async def test_sso_fail_html_for_browser(app) -> None:
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        # Expired golden token at wall clock
        r = await client.get(
            f"/auth/cms?token={GOLDEN_SSO_TOKEN}",
            headers={"accept": "text/html,application/xhtml+xml"},
        )
        assert r.status_code == 401
        assert "text/html" in r.headers.get("content-type", "")
        assert "Không đăng nhập được" in r.text
        assert "Đăng nhập bằng tài khoản CMS" in r.text
        assert '{"detail"' not in r.text


@pytest.mark.asyncio
async def test_sso_fail_json_for_api_client(app) -> None:
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        r = await client.get(
            f"/auth/cms?token={GOLDEN_SSO_TOKEN}",
            headers={"accept": "application/json"},
        )
        assert r.status_code == 401
        # FastAPI JSON error for non-HTML clients
        data = r.json()
        assert "detail" in data
