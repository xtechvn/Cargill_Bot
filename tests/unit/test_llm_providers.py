"""LLM presets — OpenAI-compatible providers + fake LLM smoke."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from cuong_agent.config import LlmProvider, Settings
from cuong_agent.llm import (
    build_chat_model,
    prefers_serial_tool_calls,
    resolve_api_key,
    resolve_llm_base_url,
)
from cuong_agent.testing.fake_llm import ScriptedChatModel, tool_call


@pytest.mark.parametrize(
    ("provider", "expected_base"),
    [
        (LlmProvider.GROQ, "https://api.groq.com/openai/v1"),
        (LlmProvider.OPENROUTER, "https://openrouter.ai/api/v1"),
        (LlmProvider.OLLAMA, "http://localhost:11434/v1"),
        (LlmProvider.XAI, "https://api.x.ai/v1"),
    ],
)
def test_resolve_base_url_presets(provider: LlmProvider, expected_base: str) -> None:
    s = Settings(llm_provider=provider, llm_base_url="https://api.x.ai/v1")
    assert resolve_llm_base_url(s) == expected_base


def test_gemini_native_has_no_openai_base() -> None:
    s = Settings(llm_provider=LlmProvider.GEMINI, gemini_via_openai=False)
    assert resolve_llm_base_url(s) is None


def test_gemini_via_openai_base() -> None:
    s = Settings(
        llm_provider=LlmProvider.GEMINI,
        gemini_via_openai=True,
        llm_base_url="https://api.x.ai/v1",
    )
    assert resolve_llm_base_url(s) == ("https://generativelanguage.googleapis.com/v1beta/openai/")


def test_custom_base_url_respected() -> None:
    s = Settings(
        llm_provider=LlmProvider.OPENAI_COMPATIBLE,
        llm_base_url="https://my-proxy.example/v1",
    )
    assert resolve_llm_base_url(s) == "https://my-proxy.example/v1"


def test_ollama_empty_key_placeholder() -> None:
    s = Settings(llm_provider=LlmProvider.OLLAMA, llm_api_key=None)
    assert resolve_api_key(s) == "ollama"


def test_explicit_key_kept() -> None:
    s = Settings(llm_provider=LlmProvider.GROQ, llm_api_key=SecretStr("gsk-test"))
    assert resolve_api_key(s) == "gsk-test"


def test_serial_tool_calls_preference() -> None:
    assert prefers_serial_tool_calls(LlmProvider.OLLAMA) is True
    assert prefers_serial_tool_calls(LlmProvider.GEMINI) is True
    assert prefers_serial_tool_calls(LlmProvider.XAI) is False


def test_build_chat_model_openai_compatible_kwargs(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChatOpenAI)
    s = Settings(
        llm_provider=LlmProvider.GROQ,
        llm_api_key=SecretStr("gsk"),
        llm_base_url="https://api.x.ai/v1",
        llm_model="grok-2-latest",
    )
    build_chat_model(s)
    assert captured["base_url"] == "https://api.groq.com/openai/v1"
    assert captured["model"] == "llama-3.3-70b-versatile"
    assert captured.get("model_kwargs") == {"parallel_tool_calls": False}
    assert captured["api_key"] == "gsk"


def test_build_ollama_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hermetic: không đọc .env / LLM_* từ máy owner (Gemini URL không được lọt)."""
    captured: dict[str, object] = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChatOpenAI)
    for key in list(__import__("os").environ):
        if key.startswith("LLM_") or key in {"GEMINI_VIA_OPENAI"}:
            monkeypatch.delenv(key, raising=False)

    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        llm_provider=LlmProvider.OLLAMA,
        llm_api_key=None,
        llm_base_url="https://api.x.ai/v1",  # default sentinel → resolve sang Ollama preset
        llm_model="grok-2-latest",
        gemini_via_openai=False,
    )
    build_chat_model(s)
    assert captured["api_key"] == "ollama"
    assert captured["base_url"] == "http://localhost:11434/v1"
    assert captured.get("model_kwargs") == {"parallel_tool_calls": False}


def test_fake_llm_tool_calling_still_works() -> None:
    """Scripted path không phụ thuộc provider mạng."""
    model = ScriptedChatModel(
        scripts=[tool_call("get_counts_by_stage", {}), "Có 10 xe đang chờ đăng ký."]
    )
    bound = model.bind_tools([])
    assert bound is model
    result = model.invoke([])
    assert result.tool_calls
    assert result.tool_calls[0]["name"] == "get_counts_by_stage"
