"""Registry tool + access map gộp từ nhiều MCP server."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.tools import BaseTool

from cuong_agent.config import ToolAccessLevel
from cuong_agent.permissions.classifier import PermissionClassifier


class ToolRegistry:
    """Giữ tools LangChain và PermissionClassifier tương ứng."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}
        self._access: dict[str, ToolAccessLevel] = {}

    def register(
        self,
        tools: Sequence[BaseTool],
        tool_access: dict[str, ToolAccessLevel] | None = None,
    ) -> None:
        access = tool_access or {}
        for tool in tools:
            name = tool.name
            self._tools[name] = tool
            self._access[name] = access.get(name, ToolAccessLevel.REQUIRES_APPROVAL)

    def get(self, name: str) -> BaseTool:
        if name not in self._tools:
            msg = f"Không có tool: {name}"
            raise KeyError(msg)
        return self._tools[name]

    def list_tools(self) -> list[BaseTool]:
        return list(self._tools.values())

    def classifier(self) -> PermissionClassifier:
        return PermissionClassifier(self._access)

    def filter_names(self, allowed: frozenset[str] | set[str]) -> ToolRegistry:
        """Trả registry mới chỉ gồm tool trong allowlist (không đăng ký với model nếu thiếu)."""
        out = ToolRegistry()
        for name, tool in self._tools.items():
            if name in allowed:
                out._tools[name] = tool
                out._access[name] = self._access.get(name, ToolAccessLevel.REQUIRES_APPROVAL)
        return out

    def as_openai_tools(self) -> list[dict[str, Any]]:
        """Schema đơn giản cho fake LLM / evals."""
        result: list[dict[str, Any]] = []
        for tool in self._tools.values():
            schema: dict[str, Any] = {}
            args_schema = getattr(tool, "args_schema", None)
            if args_schema is not None:
                try:
                    model_json_schema = getattr(args_schema, "model_json_schema", None)
                    if callable(model_json_schema):
                        schema = model_json_schema()
                except Exception:
                    schema = {}
            result.append(
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "access": self._access[tool.name].value,
                    "parameters": schema,
                }
            )
        return result
