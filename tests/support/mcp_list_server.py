"""MCP stdio tối giản — trả JSON string (adapter bọc text blocks)."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cuong_agent.testing.inprocess_cms import FakeCmsBackend

mcp = FastMCP("test-cms-list")
_backend = FakeCmsBackend()


@mcp.tool()
def list_vehicles(date: str | None = None) -> str:
    """Liệt kê xe theo ngày."""
    return _backend.list_vehicles(date=date)


@mcp.tool()
def count_registrations(date: str, from_time: str | None = None, to_time: str | None = None) -> str:
    """Đếm đăng ký deterministic."""
    return _backend.count_registrations(date, from_time, to_time)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
