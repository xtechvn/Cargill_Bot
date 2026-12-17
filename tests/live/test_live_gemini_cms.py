"""Opt-in live e2e: pytest -m live (cần LLM_API_KEY + CMS_API_BASE_URL)."""

from __future__ import annotations

import os

import pytest

from cuong_agent.config import Settings
from cuong_agent.graph.builder import create_runtime, open_checkpointer

pytestmark = pytest.mark.live


def _live_enabled() -> bool:
    return os.environ.get("RUN_LIVE_E2E", "").lower() in {"1", "true", "yes"}


@pytest.mark.asyncio
async def test_live_gemini_plate_query(tmp_path: object) -> None:
    if not _live_enabled():
        pytest.skip("Set RUN_LIVE_E2E=1 để chạy live")
    settings = Settings()
    if not settings.llm_api_key:
        pytest.skip("LLM_API_KEY trống")
    if not settings.cms_api_read_key and not settings.cms_api_key:
        pytest.skip("CMS key trống")

    # Dùng memory/async sqlite tạm
    from pathlib import Path

    settings.sqlite_path = Path(str(tmp_path)) / "live.sqlite"  # type: ignore[arg-type]
    async with open_checkpointer(settings) as cp:
        runtime = await create_runtime(settings, checkpointer=cp)
        result = await runtime.chat(
            "Cho tôi thông tin biển số xe 30G57371",
            thread_id="live-1",
        )
    msgs = result.get("messages") or []
    assert msgs
    # Không raise thought_signature / NotImplementedError
    text = " ".join(str(getattr(m, "content", "")) for m in msgs)
    assert len(text) > 0
