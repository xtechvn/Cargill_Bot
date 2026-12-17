"""Gemini thought_signature round-trip helpers (OpenAI-compatible path)."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage


def extract_thought_signatures(message: AIMessage) -> dict[str, str]:
    """
    Lấy thought_signature theo tool_call id từ AIMessage.

    Gemini 3 (OpenAI-compat) gửi trong:
      tool_calls[].extra_content.google.thought_signature
    hoặc additional_kwargs / response_metadata.
    """
    out: dict[str, str] = {}
    raw_calls = message.additional_kwargs.get("tool_calls") or []
    if isinstance(raw_calls, list):
        for tc in raw_calls:
            if not isinstance(tc, dict):
                continue
            tid = tc.get("id")
            extra = tc.get("extra_content") or {}
            google = extra.get("google") if isinstance(extra, dict) else None
            sig = None
            if isinstance(google, dict):
                sig = google.get("thought_signature")
            if tid and sig:
                out[str(tid)] = str(sig)

    # LangChain đôi khi đưa vào response_metadata
    meta = getattr(message, "response_metadata", None) or {}
    if isinstance(meta, dict):
        nested = meta.get("thought_signatures") or meta.get("google", {}).get("thought_signatures")
        if isinstance(nested, dict):
            out.update({str(k): str(v) for k, v in nested.items()})

    for tc in message.tool_calls or []:
        tid = tc.get("id")
        if not tid or tid in out:
            continue
        # một số bản ghi signature trên từng tool_call dict
        extra = tc.get("extra_content") if isinstance(tc, dict) else None
        if isinstance(extra, dict):
            google = extra.get("google") or {}
            sig = google.get("thought_signature") if isinstance(google, dict) else None
            if sig:
                out[str(tid)] = str(sig)
    return out


def attach_thought_signatures(message: AIMessage, signatures: dict[str, str]) -> AIMessage:
    """Gắn lại thought_signature vào additional_kwargs.tool_calls để echo về Gemini."""
    if not signatures:
        return message
    raw = message.additional_kwargs.get("tool_calls")
    if not isinstance(raw, list) or not raw:
        # dựng lại từ tool_calls chuẩn
        rebuilt: list[dict[str, Any]] = []
        for tc in message.tool_calls or []:
            tid = str(tc.get("id") or "")
            entry: dict[str, Any] = {
                "id": tid,
                "type": "function",
                "function": {
                    "name": tc.get("name"),
                    "arguments": _args_json(tc.get("args")),
                },
            }
            sig = signatures.get(tid)
            if sig:
                entry["extra_content"] = {"google": {"thought_signature": sig}}
            rebuilt.append(entry)
        kwargs = dict(message.additional_kwargs)
        kwargs["tool_calls"] = rebuilt
        return message.model_copy(update={"additional_kwargs": kwargs})

    new_calls: list[Any] = []
    for tc in raw:
        if not isinstance(tc, dict):
            new_calls.append(tc)
            continue
        tid = str(tc.get("id") or "")
        sig = signatures.get(tid)
        if not sig:
            new_calls.append(tc)
            continue
        updated = dict(tc)
        raw_extra = updated.get("extra_content")
        extra: dict[str, Any] = dict(raw_extra) if isinstance(raw_extra, dict) else {}
        raw_google = extra.get("google")
        google: dict[str, Any] = dict(raw_google) if isinstance(raw_google, dict) else {}
        google["thought_signature"] = sig
        extra["google"] = google
        updated["extra_content"] = extra
        new_calls.append(updated)
    kwargs = dict(message.additional_kwargs)
    kwargs["tool_calls"] = new_calls
    return message.model_copy(update={"additional_kwargs": kwargs})


def preserve_gemini_signatures_in_messages(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Đảm bảo mọi AIMessage có tool_calls vẫn mang thought_signature trong additional_kwargs."""
    out: list[BaseMessage] = []
    for msg in messages:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            sigs = extract_thought_signatures(msg)
            out.append(attach_thought_signatures(msg, sigs) if sigs else msg)
        else:
            out.append(msg)
    return out


def _args_json(args: Any) -> str:
    import json

    if isinstance(args, str):
        return args
    return json.dumps(args or {}, ensure_ascii=False)
