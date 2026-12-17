"""Kết nối MCP qua langchain-mcp-adapters (stdio + streamable HTTP)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any

from langchain_core.tools import BaseTool

from cuong_agent.cms.client import CmsSettings
from cuong_agent.config import McpServerConfig, McpTransport, load_mcp_servers
from cuong_agent.mcp.registry import ToolRegistry
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.mcp")


def resolve_mcp_command(command: str | None) -> str:
    """
    Dùng sys.executable khi YAML ghi 'python' / 'python3' — tránh
    'No module named mcp' ngoài `uv run`.
    """
    if not command or command in {"python", "python3", "py"}:
        return sys.executable
    return command


@dataclass
class McpToolBundle:
    registry: ToolRegistry
    # Giữ client sessions sống nếu adapter yêu cầu
    sessions: list[Any]


def _stdio_env(
    extra: dict[str, str] | None,
    *,
    inject_cms: bool,
    chat_mode: str | None = None,
    enable_write_tools: bool | None = None,
) -> dict[str, str]:
    """
    Env cho subprocess: kế thừa process cha + ghi đè CMS_* từ CmsSettings
    để VERIFY_SSL / CA_BUNDLE chắc chắn tới MCP server.
    """
    env = dict(os.environ)
    if inject_cms:
        env.update(CmsSettings().subprocess_env())
    if chat_mode is not None:
        env["CHAT_MODE"] = chat_mode
    if enable_write_tools is not None:
        env["ENABLE_WRITE_TOOLS"] = "true" if enable_write_tools else "false"
    if extra:
        env.update(extra)
    return env


async def load_mcp_tools(
    servers: list[McpServerConfig] | None = None,
    *,
    chat_mode: str | None = None,
    enable_write_tools: bool | None = None,
) -> McpToolBundle:
    """
    Load tools động từ danh sách MCP server cấu hình.

    Dùng MultiServerMCPClient khi có sẵn; fallback load từng server.
    """
    configs = servers if servers is not None else load_mcp_servers()
    registry = ToolRegistry()
    sessions: list[Any] = []

    if not configs:
        log.warning("no_mcp_servers_configured")
        return McpToolBundle(registry=registry, sessions=sessions)

    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient
    except ImportError as exc:
        msg = "langchain-mcp-adapters chưa được cài"
        raise RuntimeError(msg) from exc

    connections: dict[str, dict[str, Any]] = {}
    access_by_server: dict[str, dict[str, Any]] = {}

    for cfg in configs:
        access_by_server[cfg.name] = cfg.tool_access
        if cfg.transport == McpTransport.STDIO:
            if not cfg.command:
                msg = f"MCP server {cfg.name}: transport=stdio cần command"
                raise ValueError(msg)
            inject_cms = cfg.name == "cms" or "cms_server" in " ".join(cfg.args)
            connections[cfg.name] = {
                "transport": "stdio",
                "command": resolve_mcp_command(cfg.command),
                "args": cfg.args,
                "env": _stdio_env(
                    cfg.env or None,
                    inject_cms=inject_cms,
                    chat_mode=chat_mode,
                    enable_write_tools=enable_write_tools,
                ),
            }
        elif cfg.transport == McpTransport.STREAMABLE_HTTP:
            if not cfg.url:
                msg = f"MCP server {cfg.name}: transport=streamable_http cần url"
                raise ValueError(msg)
            entry: dict[str, Any] = {
                "transport": "streamable_http",
                "url": cfg.url,
            }
            if cfg.headers:
                entry["headers"] = cfg.headers
            connections[cfg.name] = entry

    client = MultiServerMCPClient(connections)  # type: ignore[arg-type]
    sessions.append(client)

    from cuong_agent.cms.mcp_unwrap import wrap_tool_unwrap_mcp

    tools: list[BaseTool] = await client.get_tools()
    tools = [wrap_tool_unwrap_mcp(t) for t in tools]
    # Gộp access map — nếu trùng tên, server sau ghi đè
    merged_access: dict[str, Any] = {}
    for cfg in configs:
        merged_access.update(cfg.tool_access)

    registry.register(tools, merged_access)
    log.info("mcp_tools_loaded", count=len(tools), names=[t.name for t in tools])
    return McpToolBundle(registry=registry, sessions=sessions)
