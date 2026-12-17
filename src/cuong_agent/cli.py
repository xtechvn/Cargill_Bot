"""CLI entry: chat / serve / doctor."""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from cuong_agent.config import Settings
from cuong_agent.graph.builder import create_runtime, open_checkpointer
from cuong_agent.messages_text import normalize_message_content
from cuong_agent.observability.logging_setup import configure_logging


def _print_messages(messages: list[Any]) -> None:
    for msg in messages:
        if isinstance(msg, HumanMessage):
            continue
        if isinstance(msg, AIMessage):
            text = normalize_message_content(msg.content)
            if text:
                print(f"\n🤖 {text}")
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    print(
                        f"  🔧 tool → {tc['name']}({json.dumps(tc.get('args', {}), ensure_ascii=False)})"
                    )
        elif isinstance(msg, ToolMessage):
            tool_text = normalize_message_content(msg.content)
            print(f"  📦 {msg.name}: {tool_text[:500]}")


async def _interactive(settings: Settings) -> None:
    async with open_checkpointer(settings) as cp:
        runtime = await create_runtime(settings, checkpointer=cp)
        thread_id = str(uuid4())
        auto = False
        print("Cuong Agent CLI — gõ /quit để thoát, /auto on|off để bật auto-approve.\n")
        while True:
            try:
                line = input("Bạn> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            if line in {"/quit", "/exit"}:
                break
            if line.startswith("/auto"):
                parts = line.split()
                auto = len(parts) > 1 and parts[1] == "on"
                print(f"auto_approve = {auto}")
                continue

            try:
                result = await runtime.chat(line, thread_id=thread_id, auto_approve=auto)
            except Exception as exc:
                print(f"\n❌ Lỗi: {type(exc).__name__}: {exc}")
                continue
            _print_messages(result.get("messages") or [])

            state = await runtime.aget_state(thread_id)
            tasks = getattr(state, "tasks", None) or []
            pending = []
            for task in tasks:
                for item in getattr(task, "interrupts", None) or []:
                    value = getattr(item, "value", item)
                    if isinstance(value, dict) and value.get("type") == "approval_required":
                        pending = value.get("pending_writes", [])

            if pending:
                print("\n⚠️  Cần duyệt thao tác ghi:")
                for pw in pending:
                    print(
                        f"  - {pw['tool_name']} {json.dumps(pw['arguments'], ensure_ascii=False)}"
                    )
                    print(f"    request_id={pw['request_id']}")
                choice = input("Duyệt? [a]pprove / [r]eject / [e]dit JSON args> ").strip().lower()
                decisions = []
                for pw in pending:
                    if choice.startswith("r"):
                        decisions.append({"kind": "reject", "request_id": pw["request_id"]})
                    elif choice.startswith("e"):
                        raw = input("Args JSON> ").strip()
                        args = json.loads(raw) if raw else pw["arguments"]
                        decisions.append(
                            {"kind": "edit", "request_id": pw["request_id"], "arguments": args}
                        )
                    else:
                        decisions.append({"kind": "approve", "request_id": pw["request_id"]})
                result = await runtime.resume_approval(thread_id=thread_id, decisions=decisions)
                _print_messages(result.get("messages") or [])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Cuong Agent")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("chat", help="Chat CLI tương tác")
    serve = sub.add_parser("serve", help="Chạy FastAPI + UI")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    doctor = sub.add_parser("doctor", help="Kiểm tra .env / CMS / LLM (không sửa file)")
    doctor.add_argument("--no-live-llm", action="store_true")

    args = parser.parse_args(argv)
    settings = Settings()
    configure_logging(settings.log_level)

    if args.cmd == "doctor":
        from cuong_agent.doctor import run_doctor

        report = run_doctor(live_llm=not args.no_live_llm)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        cms_ok = bool(report["cms"].get("ok"))
        llm_ok = bool(report["llm"].get("ok"))
        raise SystemExit(0 if cms_ok and llm_ok else 1)

    if args.cmd == "serve":
        import uvicorn

        from cuong_agent.api.app import create_app

        host = args.host or settings.api_host
        port = args.port or settings.api_port
        uvicorn.run(create_app(settings=settings), host=host, port=port)
        return

    if args.cmd in (None, "chat"):
        asyncio.run(_interactive(settings))
        return

    parser.print_help()


if __name__ == "__main__":
    main()
