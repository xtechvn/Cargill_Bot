"""E2E: langchain MCP adapter (stdio) — unwrap text blocks, counts đúng."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cuong_agent.cms.answer_guard import finalize_staff_answer
from cuong_agent.cms.stages import annotate_and_enrich_tool_content
from cuong_agent.config import McpServerConfig, McpTransport, ToolAccessLevel

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "tests" / "support" / "mcp_list_server.py"

pytest.importorskip("langchain_mcp_adapters")
pytest.importorskip("mcp")


def test_stdio_mcp_list_vehicles_unwrap_counts() -> None:
    import asyncio

    asyncio.run(_stdio_mcp_list_vehicles_unwrap_counts())


async def _stdio_mcp_list_vehicles_unwrap_counts() -> None:
    from cuong_agent.mcp.client import load_mcp_tools

    cfg = McpServerConfig(
        name="cms",
        transport=McpTransport.STDIO,
        command="python",
        args=[str(SERVER)],
        env={
            "PYTHONPATH": os.pathsep.join(
                [str(ROOT / "src"), str(ROOT), os.environ.get("PYTHONPATH", "")]
            )
        },
        tool_access={
            "list_vehicles": ToolAccessLevel.READ_ONLY,
            "count_registrations": ToolAccessLevel.READ_ONLY,
        },
    )
    bundle = await load_mcp_tools([cfg])
    names = {t.name for t in bundle.registry.list_tools()}
    assert "list_vehicles" in names
    assert "count_registrations" in names
    for spec in bundle.registry.as_openai_tools():
        if spec["name"] in {"list_vehicles", "count_registrations"}:
            assert spec["access"] == "read_only"

    list_tool = bundle.registry.get("list_vehicles")
    raw = await list_tool.ainvoke({"date": "2026-12-12"})
    # After adapter wrap + our unwrap: plain JSON with 12 vehicles
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    blob = json.dumps(parsed)
    assert '"type": "text"' not in blob or "vehicleNumber" in blob
    enriched = json.loads(annotate_and_enrich_tool_content(raw if isinstance(raw, str) else blob))
    cs = enriched.get("countSummary") or {}
    assert cs.get("tripCount") == 12
    assert cs.get("uniquePlates") == 10

    count_tool = bundle.registry.get("count_registrations")
    craw = await count_tool.ainvoke({"date": "2026-12-12"})
    cparsed = json.loads(craw) if isinstance(craw, str) else craw
    if isinstance(cparsed, dict) and "data" in cparsed:
        cparsed = cparsed["data"]
    assert int(cparsed["trips"]) == 12
    assert int(cparsed["unique_plates"]) == 10

    # Guard must not collapse MCP wrapper into 1 lượt / 0 xe
    fake_wrapped = json.dumps(
        {"items": [{"type": "text", "text": json.dumps(enriched, ensure_ascii=False)}]}
    )
    # enrich again from wrapped
    again = json.loads(annotate_and_enrich_tool_content(fake_wrapped))
    assert (again.get("countSummary") or {}).get("tripCount") == 12
    ans = finalize_staff_answer(
        "Có 1 lượt đăng ký, 0 xe khác nhau",
        [("count_registrations", json.dumps(cparsed))],
        user_text="Ngày 12/12/2026 có bao nhiêu xe đăng ký?",
    )
    assert "12 lượt" in ans
    assert "10 xe" in ans
    assert "1 lượt đăng ký, 0 xe" not in ans
