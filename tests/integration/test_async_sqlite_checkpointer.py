"""E2E: AsyncSqliteSaver + multi-turn cùng thread (bug NotImplementedError)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cuong_agent.config import Settings
from cuong_agent.graph.builder import create_runtime
from cuong_agent.persistence.checkpointer import open_checkpointer
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call
from cuong_agent.testing.inprocess_cms import build_cms_registry


@pytest.mark.asyncio
async def test_async_sqlite_multi_turn(tmp_path: Path) -> None:
    settings = Settings(
        sqlite_path=tmp_path / "ckpt.sqlite",
        checkpoint_backend="sqlite",
        chat_mode="staff",
        enable_write_tools=False,
        chat_timeout_s=60,
    )
    registry, _ = build_cms_registry()
    model = ScriptedChatModel(
        scripts=[
            tool_call("get_vehicle_by_plate", {"plate": "30G57371"}, call_id="a1"),
            "Lượt 1: xe ở factory.",
            tool_call("get_counts_by_stage", {}, call_id="a2"),
            "Lượt 2: có 10 xe registered.",
        ]
    )
    async with open_checkpointer(settings) as cp:
        runtime = await create_runtime(
            settings,
            model=model,
            registry=registry,
            checkpointer=cp,
        )
        r1 = await runtime.chat("xe 30G57371?", thread_id="multi-1")
        blob = " ".join(str(getattr(m, "content", "")) for m in r1["messages"])
        assert "Đã vào nhà máy" in blob or "factory" in blob or "Lượt 1" in blob
        r2 = await runtime.chat("đếm theo bước?", thread_id="multi-1")
        assert any("10" in str(getattr(m, "content", "")) for m in r2["messages"])
        # state vẫn đọc được (async saver)
        state = await runtime.aget_state("multi-1")
        assert state is not None
        # không raise NotImplementedError trên ainvoke lần 2
        msgs = state.values.get("messages") if hasattr(state, "values") else None
        assert msgs is None or len(msgs) >= 2


@pytest.mark.asyncio
async def test_open_checkpointer_setup(tmp_path: Path) -> None:
    settings = Settings(sqlite_path=tmp_path / "s.sqlite", checkpoint_backend="sqlite")
    async with open_checkpointer(settings) as cp:
        assert hasattr(cp, "aget_tuple")
        # sync SqliteSaver không có — đây là async
        assert cp.__class__.__name__ == "AsyncSqliteSaver"
