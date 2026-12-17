"""MCP command resolves to sys.executable."""

from __future__ import annotations

import sys

from cuong_agent.mcp.client import resolve_mcp_command


def test_python_alias_uses_sys_executable() -> None:
    assert resolve_mcp_command("python") == sys.executable
    assert resolve_mcp_command("python3") == sys.executable
    assert resolve_mcp_command(None) == sys.executable
    assert resolve_mcp_command("/usr/bin/custom-python") == "/usr/bin/custom-python"
