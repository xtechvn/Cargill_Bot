"""Mọi tool đọc đã đăng ký phải có tool_access read_only tường minh."""

from __future__ import annotations

from pathlib import Path

from cuong_agent.config import ToolAccessLevel, load_mcp_servers
from cuong_agent.modes import DRIVER_TOOLS, STAFF_READ_TOOLS, WRITE_TOOLS

ROOT = Path(__file__).resolve().parents[2]


def test_cms_yaml_lists_every_read_tool() -> None:
    path = ROOT / "config" / "mcp_servers.yaml"
    configs = load_mcp_servers(path)
    cms = next(c for c in configs if c.name == "cms")
    reads = (STAFF_READ_TOOLS | DRIVER_TOOLS) - WRITE_TOOLS
    missing = sorted(name for name in reads if name not in cms.tool_access)
    assert not missing, (
        f"tool_access thiếu (mặc định requires_approval → câu trả lời rỗng): {missing}"
    )
    for name in reads:
        assert cms.tool_access[name] == ToolAccessLevel.READ_ONLY, name
    for name in WRITE_TOOLS:
        if name in cms.tool_access:
            assert cms.tool_access[name] == ToolAccessLevel.REQUIRES_APPROVAL
