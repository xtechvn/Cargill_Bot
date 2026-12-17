"""Admin unanswered report endpoint."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from cuong_agent.api.app import create_app
from cuong_agent.config import Settings
from cuong_agent.graph.builder import AgentRuntime
from cuong_agent.modes import ChatMode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.testing.inprocess_cms import build_cms_registry
from cuong_agent.unanswered.store import UnansweredStore


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    registry, _ = build_cms_registry(mode=ChatMode.STAFF, enable_write_tools=False)
    store = UnansweredStore(tmp_path / "u.sqlite")
    store.add(
        mode="staff",
        thread_id="t",
        question_masked="Hỏi về năng suất máng?",
        reason="no_suitable_tool",
        tools_tried=[],
        suggested_api_name="get_stats_summary",
    )
    settings = Settings(
        admin_token=SecretStr("secret-admin"),
        unanswered_db=tmp_path / "u.sqlite",
        enable_write_tools=False,
        chat_mode="staff",
    )

    class DummyGraph:
        async def ainvoke(self, *a: object, **k: object) -> dict[str, object]:
            return {"messages": [], "phase": "done"}

        def get_state(self, *a: object, **k: object) -> object:
            return type("S", (), {"tasks": []})()

    runtime = AgentRuntime(
        graph=DummyGraph(),
        registry=registry,
        audit=AuditLogger(tmp_path / "a.jsonl"),
        settings=settings,
        chat_mode=ChatMode.STAFF,
        unanswered_store=store,
    )
    app = create_app(runtime=runtime, settings=settings)
    return TestClient(app)


def test_admin_report_requires_token(client: TestClient) -> None:
    r = client.get("/admin/unanswered/report", params={"from": "1970-01-01", "to": "2999-01-01"})
    assert r.status_code == 401


def test_admin_report_ok(client: TestClient) -> None:
    r = client.get(
        "/admin/unanswered/report",
        params={"from": "1970-01-01T00:00:00+00:00", "to": "2999-01-01T00:00:00+00:00"},
        headers={"X-Admin-Token": "secret-admin"},
    )
    assert r.status_code == 200
    assert "Báo cáo câu hỏi chưa trả lời" in r.text
    assert "get_stats_summary" in r.text
