"""Round-trip thought_signature từ fixture Gemini."""

from __future__ import annotations

import json
from pathlib import Path

from langchain_core.messages import AIMessage

from cuong_agent.llm_gemini import (
    attach_thought_signatures,
    extract_thought_signatures,
    preserve_gemini_signatures_in_messages,
)

FIXTURE = Path(__file__).parent / "fixtures" / "gemini_thought_signature.json"


def test_extract_and_reattach_thought_signature() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    msg = AIMessage(
        content="",
        tool_calls=raw["tool_calls"],
        additional_kwargs={"tool_calls": raw["openai_tool_calls"]},
    )
    sigs = extract_thought_signatures(msg)
    assert sigs["call_plate_1"] == "sig_abc_fixture_001"

    # Giả lập ChatOpenAI đã làm mất extra_content
    stripped = AIMessage(
        content="",
        tool_calls=raw["tool_calls"],
        additional_kwargs={
            "tool_calls": [
                {
                    "id": "call_plate_1",
                    "type": "function",
                    "function": {
                        "name": "get_vehicle_by_plate",
                        "arguments": '{"plate":"30G57371"}',
                    },
                }
            ]
        },
    )
    assert "thought_signature" not in json.dumps(stripped.additional_kwargs)
    restored = attach_thought_signatures(stripped, sigs)
    blob = json.dumps(restored.additional_kwargs)
    assert "sig_abc_fixture_001" in blob
    assert "thought_signature" in blob


def test_preserve_in_message_list() -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    msg = AIMessage(
        content="",
        tool_calls=raw["tool_calls"],
        additional_kwargs={"tool_calls": raw["openai_tool_calls"]},
    )
    out = preserve_gemini_signatures_in_messages([msg])
    assert extract_thought_signatures(out[0])["call_plate_1"] == "sig_abc_fixture_001"


def test_build_native_gemini_when_provider_gemini(monkeypatch: object) -> None:
    from pydantic import SecretStr

    from cuong_agent.config import LlmProvider, Settings
    from cuong_agent.llm import build_chat_model

    captured: dict[str, object] = {}

    class FakeGemini:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("langchain_google_genai.ChatGoogleGenerativeAI", FakeGemini)
    build_chat_model(
        Settings(
            llm_provider=LlmProvider.GEMINI,
            llm_api_key=SecretStr("AIza-test"),
            llm_model="gemini-2.5-flash",
            gemini_via_openai=False,
            llm_timeout_s=60,
            llm_max_retries=1,
        )
    )
    assert captured["model"] == "gemini-2.5-flash"
    assert captured["timeout"] == 60
    assert captured["google_api_key"] == "AIza-test"
