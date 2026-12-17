"""Deterministic counts via /api/chat and /api/chat/stream — run 3x."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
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


def _client(tmp_path: Path, scripts: list[object]) -> TestClient:
    registry, _ = build_cms_registry(mode=ChatMode.STAFF, enable_write_tools=False)
    model = ScriptedChatModel(scripts=scripts)
    settings = Settings(
        chat_mode="staff",
        enable_write_tools=False,
        chat_timeout_s=30,
        llm_timeout_s=10,
    )
    graph = build_agent_graph(
        model,
        registry,
        AuditLogger(tmp_path / "a.jsonl"),
        build_memory_checkpointer(),
        chat_mode=ChatMode.STAFF,
    )
    rt = AgentRuntime(
        graph=graph,
        registry=registry,
        audit=AuditLogger(tmp_path / "b.jsonl"),
        settings=settings,
        chat_mode=ChatMode.STAFF,
    )
    return TestClient(create_app(runtime=rt, settings=settings))


def _scripts_wrong_then_tool() -> list[object]:
    # LLM invents wrong unique count — answer_guard must rewrite from tool
    return [
        tool_call("count_registrations", {"date": "2026-12-12"}, call_id="c1"),
        AIMessage(content="Hôm qua có **11 xe khác nhau** và 12 lượt đăng ký."),
    ]


@pytest.mark.parametrize("run", [1, 2, 3])
def test_api_chat_count_dec12_rewrites_wrong_llm(tmp_path: Path, run: int) -> None:
    client = _client(tmp_path / f"c{run}", _scripts_wrong_then_tool())
    res = client.post(
        "/api/chat",
        json={"message": "Ngày 12/12/2026 có bao nhiêu xe đăng ký?", "thread_id": f"t-c-{run}"},
    )
    assert res.status_code == 200
    msgs = [m for m in res.json()["messages"] if m["role"] == "assistant"]
    text = msgs[-1]["text"]
    assert "12 lượt" in text
    assert "10 xe" in text
    assert "11 xe" not in text


@pytest.mark.parametrize("run", [1, 2, 3])
def test_api_stream_count_dec12_done_text(tmp_path: Path, run: int) -> None:
    client = _client(tmp_path / f"s{run}", _scripts_wrong_then_tool())
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "Đếm đăng ký 12/12/2026", "thread_id": f"t-s-{run}"},
    ) as res:
        assert res.status_code == 200
        done_text = ""
        buf = ""
        for chunk in res.iter_text():
            buf += chunk
        for part in buf.split("\n\n"):
            line = "".join(ln[5:].strip() for ln in part.split("\n") if ln.startswith("data:"))
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "done":
                done_text = ev.get("text") or ""
        assert "12 lượt" in done_text
        assert "10 xe" in done_text


@pytest.mark.parametrize("run", [1, 2, 3])
def test_api_chat_morning_zero(tmp_path: Path, run: int) -> None:
    scripts = [
        tool_call(
            "count_registrations",
            {"date": "2026-12-12", "from_time": "01:00", "to_time": "11:00"},
            call_id="m1",
        ),
        AIMessage(content="Có 1 lượt thiếu thời gian đăng ký."),
    ]
    client = _client(tmp_path / f"m{run}", scripts)
    res = client.post(
        "/api/chat",
        json={
            "message": "Ngày hôm qua từ 1h đến 11h sáng có bao nhiêu xe?",
            "thread_id": f"t-m-{run}",
        },
    )
    msgs = [m for m in res.json()["messages"] if m["role"] == "assistant"]
    text = msgs[-1]["text"]
    assert "0 lượt" in text or "Trong khung giờ" in text
    assert "12/12" in text or "12/12/2026" in text
    assert "1 lượt thiếu" not in text


def test_api_chat_never_empty_assistant(tmp_path: Path) -> None:
    client = _client(tmp_path, [AIMessage(content="")])
    res = client.post("/api/chat", json={"message": "xin chào", "thread_id": "empty-1"})
    assert res.status_code == 200
    msgs = [m for m in res.json()["messages"] if m["role"] == "assistant"]
    assert msgs
    assert (msgs[-1]["text"] or "").strip()


def test_force_count_when_llm_skips_tool(tmp_path: Path) -> None:
    client = _client(tmp_path, [AIMessage(content="Hôm nay có 0 lượt đăng ký.")])
    res = client.post(
        "/api/chat",
        json={
            "message": "Ngày 12/12/2026 có bao nhiêu xe đăng ký?",
            "thread_id": "force-1",
        },
    )
    text = [m["text"] for m in res.json()["messages"] if m["role"] == "assistant"][-1]
    assert "12 lượt" in text
    assert "10 xe" in text
    assert "0 lượt" not in text or "khung giờ" in text
