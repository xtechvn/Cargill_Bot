"""cuong-agent doctor — kiểm tra .env / CMS / LLM (read-only)."""

from __future__ import annotations

import json
import time
from typing import Any

from langchain_core.messages import HumanMessage

from cuong_agent.cms.client import CmsChatbotClient, CmsSettings
from cuong_agent.cms.errors import CmsApiError
from cuong_agent.config import Settings
from cuong_agent.llm import build_chat_model
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call


def _status(value: str | None) -> str:
    if value is None or value.strip() == "":
        return "empty"
    return "set"


def check_env(settings: Settings) -> list[dict[str, str]]:
    rows = [
        ("LLM_PROVIDER", settings.llm_provider.value),
        (
            "LLM_API_KEY",
            _status(settings.llm_api_key.get_secret_value() if settings.llm_api_key else None),
        ),
        ("LLM_MODEL", settings.llm_model),
        ("CHAT_MODE", settings.chat_mode),
        ("ENABLE_WRITE_TOOLS", str(settings.enable_write_tools).lower()),
        ("CMS_API_BASE_URL", settings.cms_api_base_url),
        (
            "CMS_API_READ_KEY",
            _status(
                settings.cms_api_read_key.get_secret_value() if settings.cms_api_read_key else None
            ),
        ),
        (
            "CMS_API_DRIVER_KEY",
            _status(
                settings.cms_api_driver_key.get_secret_value()
                if settings.cms_api_driver_key
                else None
            ),
        ),
        (
            "CMS_API_KEY",
            _status(settings.cms_api_key.get_secret_value() if settings.cms_api_key else None),
        ),
        (
            "ADMIN_TOKEN",
            _status(settings.admin_token.get_secret_value() if settings.admin_token else None),
        ),
        ("LLM_TIMEOUT_S", str(settings.llm_timeout_s)),
        ("CHAT_TIMEOUT_S", str(settings.chat_timeout_s)),
    ]
    return [{"key": k, "value": v} for k, v in rows]


def check_cms(settings: Settings) -> dict[str, Any]:
    cms = CmsSettings(
        cms_api_base_url=settings.cms_api_base_url,
        cms_api_key=settings.cms_api_key,
        cms_api_read_key=settings.cms_api_read_key,
        cms_api_driver_key=settings.cms_api_driver_key,
        cms_api_verify_ssl=settings.cms_api_verify_ssl,
        cms_api_ca_bundle=settings.cms_api_ca_bundle,
        chat_mode=settings.chat_mode,
    )
    started = time.perf_counter()
    try:
        with CmsChatbotClient(cms, key_role="read") as client:
            data = client.get_counts_by_stage()
        ms = (time.perf_counter() - started) * 1000
        return {"ok": True, "latency_ms": round(ms, 1), "sample": data}
    except CmsApiError as exc:
        ms = (time.perf_counter() - started) * 1000
        return {"ok": False, "latency_ms": round(ms, 1), "error": exc.code, "message": str(exc)}
    except Exception as exc:
        ms = (time.perf_counter() - started) * 1000
        return {
            "ok": False,
            "latency_ms": round(ms, 1),
            "error": type(exc).__name__,
            "message": str(exc),
        }


def check_llm_tool_roundtrip(settings: Settings, *, live: bool = True) -> dict[str, Any]:
    """
    Một vòng tool-call: bind tool giả → model gọi tool → model trả lời.
    live=False: dùng ScriptedChatModel (luôn pass, đo timing nội bộ).
    """
    started = time.perf_counter()
    try:
        if not live:
            model: Any = ScriptedChatModel(
                scripts=[tool_call("ping", {}), "pong"],
            )
        else:
            model = build_chat_model(settings)

        from langchain_core.tools import tool

        @tool
        def ping() -> str:
            """Health ping tool for doctor."""
            return "pong"

        bound = model.bind_tools([ping])
        t0 = time.perf_counter()
        first = bound.invoke([HumanMessage(content="Gọi tool ping rồi trả lời pong")])
        t1 = time.perf_counter()
        # Nếu model gọi tool, giả lập ToolMessage và gọi lại
        from langchain_core.messages import AIMessage, ToolMessage

        messages: list[Any] = [HumanMessage(content="Gọi tool ping rồi trả lời pong"), first]
        if isinstance(first, AIMessage) and first.tool_calls:
            for tc in first.tool_calls:
                messages.append(ToolMessage(content="pong", tool_call_id=tc["id"], name=tc["name"]))
            second = bound.invoke(messages)
            messages.append(second)
        ms = (time.perf_counter() - started) * 1000
        return {
            "ok": True,
            "latency_ms": round(ms, 1),
            "first_leg_ms": round((t1 - t0) * 1000, 1),
            "provider": settings.llm_provider.value,
            "model": settings.llm_model,
            "had_tool_calls": bool(getattr(first, "tool_calls", None)),
        }
    except Exception as exc:
        ms = (time.perf_counter() - started) * 1000
        return {
            "ok": False,
            "latency_ms": round(ms, 1),
            "provider": settings.llm_provider.value,
            "model": settings.llm_model,
            "error": type(exc).__name__,
            "message": str(exc)[:300],
        }


def run_doctor(*, live_llm: bool = True) -> dict[str, Any]:
    settings = Settings()
    report = {
        "env": check_env(settings),
        "cms": check_cms(settings),
        "llm": check_llm_tool_roundtrip(settings, live=live_llm),
    }
    return report


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Doctor: env / CMS / LLM")
    parser.add_argument("--no-live-llm", action="store_true", help="Không gọi LLM thật")
    args = parser.parse_args()
    report = run_doctor(live_llm=not args.no_live_llm)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    cms_ok = bool(report["cms"].get("ok"))
    llm_ok = bool(report["llm"].get("ok"))
    raise SystemExit(0 if cms_ok and llm_ok else 1)


if __name__ == "__main__":
    main()
