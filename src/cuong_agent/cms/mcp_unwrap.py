"""Gỡ envelope MCP {items:[{type:text,text:<json>}]} về JSON thuần."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool


def _is_text_block(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    if obj.get("type") != "text":
        return False
    return isinstance(obj.get("text"), str)


def _join_text_blocks(blocks: list[Any]) -> str | None:
    if not blocks or not all(_is_text_block(b) for b in blocks):
        return None
    return "".join(str(b.get("text") or "") for b in blocks)


def unwrap_mcp_text_blocks(content: Any, *, _depth: int = 0) -> Any:
    """
    json.loads nếu là str; nếu dict chỉ có (gần như) key ``items`` thì lấy items;
    nếu list/items toàn {type:text, text:str} (có thể kèm id) thì join text rồi parse JSON.
    Recurse vài lớp. Payload list xe thật (vehicleNumber) không bị gỡ nhầm.
    """
    if _depth > 5 or content is None:
        return content

    parsed: Any = content
    if isinstance(content, str):
        s = content.strip()
        if not s:
            return content
        try:
            parsed = json.loads(s)
        except json.JSONDecodeError:
            return content

    if isinstance(parsed, list):
        joined = _join_text_blocks(parsed)
        if joined is not None:
            return unwrap_mcp_text_blocks(joined, _depth=_depth + 1)
        return parsed

    if isinstance(parsed, dict):
        items = parsed.get("items")
        keys = {k for k in parsed if k not in {"id"}}
        only_items = keys <= {"items"} and "items" in parsed
        if (
            isinstance(items, list)
            and _join_text_blocks(items) is not None
            and (only_items or all(_is_text_block(x) for x in items))
        ):
            joined = _join_text_blocks(items)
            if joined is not None:
                return unwrap_mcp_text_blocks(joined, _depth=_depth + 1)
        return parsed

    return parsed


def tool_content_to_json_str(content: Any) -> str:
    """Chuẩn hóa kết quả tool thành JSON/text thuần (sau unwrap MCP)."""
    unwrapped = unwrap_mcp_text_blocks(content)
    if isinstance(unwrapped, str):
        return unwrapped
    try:
        return json.dumps(unwrapped, ensure_ascii=False, default=str)
    except TypeError:
        return str(unwrapped)


def wrap_tool_unwrap_mcp(tool: BaseTool) -> BaseTool:
    """Bọc tool MCP: ainvoke luôn trả JSON thuần (mọi consumer)."""

    async def _arun(*args: Any, **kwargs: Any) -> str:
        payload: Any
        if kwargs:
            payload = kwargs
        elif args:
            payload = args[0]
        else:
            payload = {}
        result = await tool.ainvoke(payload)
        return tool_content_to_json_str(result)

    def _run(*args: Any, **kwargs: Any) -> str:
        payload: Any
        if kwargs:
            payload = kwargs
        elif args:
            payload = args[0]
        else:
            payload = {}
        result = tool.invoke(payload)
        return tool_content_to_json_str(result)

    schema = getattr(tool, "args_schema", None)
    try:
        return StructuredTool.from_function(
            func=_run,
            coroutine=_arun,
            name=tool.name,
            description=tool.description or tool.name,
            args_schema=schema,
        )
    except Exception:
        return StructuredTool.from_function(
            func=_run,
            coroutine=_arun,
            name=tool.name,
            description=tool.description or tool.name,
        )
