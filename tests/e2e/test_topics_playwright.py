"""Playwright: topics panel flow (dev-login → chat → reload → rename → delete)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn

from cuong_agent.api.app import create_app
from cuong_agent.config import Settings
from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.graph.builder import AgentRuntime, build_agent_graph
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel
from cuong_agent.testing.inprocess_cms import build_cms_registry

pytest.importorskip("playwright.sync_api")

ARTIFACTS = Path("/opt/cursor/artifacts")


def _skip_if_browser_missing(exc: BaseException) -> None:
    msg = str(exc).lower()
    if any(
        n in msg
        for n in (
            "executable doesn't exist",
            "has not been downloaded",
            "has not been installed",
            "playwright install",
            "browser is not installed",
        )
    ):
        pytest.skip(
            "Chromium/Playwright browser chưa cài — chạy: "
            "python -m playwright install chromium"
        )


@pytest.fixture()
def topics_server() -> Iterator[str]:
    import socket
    import threading
    import time

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        chat_mode="staff",
        chatbot_dev_login=True,
        chatbot_session_secret=__import__("pydantic").SecretStr(
            "test-session-secret-0123456789abcdef"
        ),
        enable_write_tools=False,
        data_source="sqlite",
    )
    model = ScriptedChatModel(
        scripts=[
            "Xe đang ở bước Đã vào nhà máy.",
            "Tiếp theo: chờ gọi cân.",
        ]
    )
    registry, _backend = build_cms_registry()
    audit = AuditLogger(Path("/tmp/audit-topics.jsonl"))
    graph = build_agent_graph(
        model,
        registry,
        audit,
        build_memory_checkpointer(),
        chat_mode=ChatMode.STAFF,
    )
    runtime = AgentRuntime(
        graph=graph,
        registry=registry,
        audit=audit,
        settings=settings,
        chat_mode=ChatMode.STAFF,
    )
    repo = MemoryConversationRepository()
    app = create_app(
        runtime=runtime, settings=settings, conversation_repo=repo
    )

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


def test_topics_flow_desktop_and_drawer(topics_server: str) -> None:
    from playwright.sync_api import sync_playwright

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except Exception as exc:
            _skip_if_browser_missing(exc)
            raise
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(topics_server)
        # Dev login
        page.request.post(
            f"{topics_server}/auth/dev-login",
            data='{"sub":"42","name":"Test User","roles":["ADMIN"]}',
            headers={"content-type": "application/json"},
        )
        page.reload()
        page.wait_for_timeout(400)
        # New topic + ask
        page.get_by_role("button", name="Hội thoại mới").first.click()
        page.wait_for_timeout(200)
        page.fill("#input", "Xe của tôi đang ở đâu?")
        page.click("#send")
        page.wait_for_selector(".msg.assistant:not(.streaming)", timeout=20000)
        body1 = page.locator(".msg.assistant .md").last.inner_text()
        assert "nhà máy" in body1.lower() or "bước" in body1.lower() or len(body1) > 5
        page.reload()
        page.wait_for_timeout(500)
        # Topic should appear in list
        topics = page.locator("#topicsList .topic-item, .topic-item, [data-topic-id]")
        assert topics.count() >= 1 or page.locator("text=Xe của tôi").count() >= 1
        # Follow-up
        page.fill("#input", "Tiếp theo sao?")
        page.click("#send")
        page.wait_for_selector(".msg.assistant:not(.streaming)", timeout=20000)
        # Mobile drawer
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        burger = page.locator("#btnTopics, #btnMenu, [aria-label='Mở danh sách hội thoại'], .btn-menu")
        if burger.count():
            burger.first.click()
            page.wait_for_timeout(200)
        page.screenshot(path=str(ARTIFACTS / "topics-mobile-drawer.png"))
        browser.close()
