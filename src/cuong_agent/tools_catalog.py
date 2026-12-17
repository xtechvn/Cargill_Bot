"""Sinh danh sách tool (name, description, JSON schema) từ định nghĩa code."""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from typing import Any, get_type_hints

from cuong_agent.modes import DRIVER_TOOLS, STAFF_READ_TOOLS, WRITE_TOOLS


def _schema_from_callable(fn: Callable[..., Any]) -> dict[str, Any]:
    hints = {}
    try:
        hints = get_type_hints(fn)
    except Exception:
        hints = getattr(fn, "__annotations__", {}) or {}
    props: dict[str, Any] = {}
    required: list[str] = []
    sig = inspect.signature(fn)
    for name, param in sig.parameters.items():
        if name in {"self", "cls"}:
            continue
        ann = hints.get(name, "string")
        typ = "string"
        ann_s = str(ann)
        if "int" in ann_s:
            typ = "integer"
        elif "float" in ann_s:
            typ = "number"
        elif "bool" in ann_s:
            typ = "boolean"
        props[name] = {"type": typ}
        if param.default is inspect.Parameter.empty:
            required.append(name)
    schema: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        schema["required"] = required
    return schema


def collect_tool_contracts() -> list[dict[str, Any]]:
    """Import MCP tool impls và xuất contract."""
    from sample_mcp import cms_server

    out: list[dict[str, Any]] = []
    for name, fn in sorted(cms_server._TOOL_IMPLS.items()):
        modes: list[str] = []
        if name in DRIVER_TOOLS:
            modes.append("driver")
        if name in STAFF_READ_TOOLS:
            modes.append("staff")
        if name in WRITE_TOOLS:
            modes.append("staff+ENABLE_WRITE_TOOLS")
        if not modes:
            modes = ["unknown"]
        out.append(
            {
                "name": name,
                "description": (fn.__doc__ or "").strip().split("\n")[0],
                "modes": modes,
                "parameters": _schema_from_callable(fn),
            }
        )
    return out


def render_tools_markdown(tools: list[dict[str, Any]] | None = None) -> str:
    tools = tools if tools is not None else collect_tool_contracts()
    lines = [
        "# MCP tool contracts",
        "",
        "> File này được sinh từ code (`python -m cuong_agent.tools_catalog`). Không sửa tay.",
        "",
        f"Tổng số tool định nghĩa: **{len(tools)}**",
        "",
    ]
    for t in tools:
        lines.append(f"## `{t['name']}`")
        lines.append("")
        lines.append(f"- Modes: {', '.join(t['modes'])}")
        lines.append(f"- Description: {t['description']}")
        lines.append("- JSON schema:")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(t["parameters"], ensure_ascii=False, indent=2))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--output", default="docs/tools.md")
    parser.add_argument("--check", action="store_true", help="Fail nếu docs/tools.md lệch")
    args = parser.parse_args()
    md = render_tools_markdown()
    path = Path(args.output)
    if args.check:
        if not path.exists():
            raise SystemExit(f"Missing {path}")
        existing = path.read_text(encoding="utf-8")
        if existing.strip() != md.strip():
            raise SystemExit(
                f"{path} is out of date. Run: uv run python -m cuong_agent.tools_catalog -o docs/tools.md"
            )
        print(f"OK: {path} up to date")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(md, encoding="utf-8")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
