"""Factory LLM — native Gemini + OpenAI-compatible (xAI, Groq, …)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from langchain_core.language_models.chat_models import BaseChatModel

from cuong_agent.config import LlmProvider, Settings

# Preset base URL khi LLM_BASE_URL để mặc định xAI nhưng provider đổi
_PROVIDER_DEFAULT_BASE: dict[LlmProvider, str] = {
    LlmProvider.XAI: "https://api.x.ai/v1",
    LlmProvider.OPENAI: "https://api.openai.com/v1",
    LlmProvider.GEMINI: "https://generativelanguage.googleapis.com/v1beta/openai/",
    LlmProvider.GROQ: "https://api.groq.com/openai/v1",
    LlmProvider.OPENROUTER: "https://openrouter.ai/api/v1",
    LlmProvider.OLLAMA: "http://localhost:11434/v1",
    LlmProvider.OPENAI_COMPATIBLE: "https://api.x.ai/v1",
}

_PROVIDER_DEFAULT_MODEL: dict[LlmProvider, str] = {
    LlmProvider.XAI: "grok-2-latest",
    LlmProvider.OPENAI: "gpt-4o-mini",
    LlmProvider.GEMINI: "gemini-2.0-flash",
    LlmProvider.GROQ: "llama-3.3-70b-versatile",
    LlmProvider.OPENROUTER: "google/gemini-2.0-flash-001",
    LlmProvider.OLLAMA: "qwen2.5:7b",
    LlmProvider.OPENAI_COMPATIBLE: "grok-2-latest",
}


@runtime_checkable
class ChatModelFactory(Protocol):
    def __call__(self, settings: Settings) -> BaseChatModel: ...


def resolve_llm_base_url(settings: Settings) -> str | None:
    """Base URL theo provider; Anthropic / native Gemini không dùng OpenAI base."""
    if settings.llm_provider == LlmProvider.ANTHROPIC:
        return None
    if settings.llm_provider == LlmProvider.GEMINI and not settings.gemini_via_openai:
        return None
    configured = settings.llm_base_url.strip()
    default_xai = "https://api.x.ai/v1"
    preset = _PROVIDER_DEFAULT_BASE.get(settings.llm_provider)
    if (
        preset
        and configured in {"", default_xai}
        and settings.llm_provider
        not in {
            LlmProvider.XAI,
            LlmProvider.OPENAI_COMPATIBLE,
        }
    ):
        return preset
    if settings.llm_provider == LlmProvider.OPENAI and configured == default_xai:
        return None
    return configured or preset


def resolve_api_key(settings: Settings) -> str:
    """
    API key cho ChatOpenAI / Gemini.
    Ollama không cần key thật — dùng placeholder không rỗng.
    """
    raw = settings.llm_api_key.get_secret_value() if settings.llm_api_key else ""
    raw = raw.strip()
    if raw:
        return raw
    if settings.llm_provider == LlmProvider.OLLAMA:
        return "ollama"
    return "EMPTY"


def prefers_serial_tool_calls(provider: LlmProvider) -> bool:
    """Một số endpoint ổn định hơn khi tắt parallel tool calls."""
    return provider in {LlmProvider.OLLAMA, LlmProvider.GEMINI, LlmProvider.GROQ}


def _resolve_model_name(cfg: Settings) -> str:
    model_name = cfg.llm_model
    if (
        model_name in {"grok-2-latest", ""}
        and cfg.llm_provider in _PROVIDER_DEFAULT_MODEL
        and cfg.llm_provider not in {LlmProvider.XAI, LlmProvider.OPENAI_COMPATIBLE}
    ):
        return _PROVIDER_DEFAULT_MODEL[cfg.llm_provider]
    return model_name


def build_native_gemini(settings: Settings) -> BaseChatModel:
    """ChatGoogleGenerativeAI — giữ thought_signature khi tool-calling (Gemini 3)."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    kwargs: dict[str, Any] = {
        "model": _resolve_model_name(settings),
        "temperature": settings.llm_temperature,
        "google_api_key": resolve_api_key(settings),
        "timeout": settings.llm_timeout_s,
        "max_retries": settings.llm_max_retries,
    }
    return ChatGoogleGenerativeAI(**kwargs)


def build_openai_compatible(settings: Settings) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {
        "model": _resolve_model_name(settings),
        "temperature": settings.llm_temperature,
        "api_key": resolve_api_key(settings),
        "timeout": settings.llm_timeout_s,
        "max_retries": settings.llm_max_retries,
    }
    base = resolve_llm_base_url(settings)
    if base:
        kwargs["base_url"] = base

    parallel = settings.llm_parallel_tool_calls
    if parallel is None:
        parallel = not prefers_serial_tool_calls(settings.llm_provider)
    if parallel is False:
        kwargs["model_kwargs"] = {"parallel_tool_calls": False}

    if settings.llm_provider == LlmProvider.OPENROUTER:
        kwargs["default_headers"] = {
            "HTTP-Referer": "https://cursor.com",
            "X-Title": "Cuong Cargill Chatbot",
        }

    return ChatOpenAI(**kwargs)


def build_chat_model(settings: Settings | None = None) -> BaseChatModel:
    """Tạo chat model theo provider trong Settings."""
    cfg = settings or Settings()

    if cfg.llm_provider == LlmProvider.ANTHROPIC:
        from langchain_anthropic import ChatAnthropic

        kwargs: dict[str, Any] = {
            "model": cfg.llm_model,
            "temperature": cfg.llm_temperature,
            "timeout": cfg.llm_timeout_s,
            "max_retries": cfg.llm_max_retries,
        }
        key = cfg.llm_api_key.get_secret_value() if cfg.llm_api_key else None
        if key:
            kwargs["api_key"] = key
        return ChatAnthropic(**kwargs)

    # Gemini mặc định: native SDK (tránh mất thought_signature trên OpenAI-compat)
    if cfg.llm_provider == LlmProvider.GEMINI and not cfg.gemini_via_openai:
        return build_native_gemini(cfg)

    return build_openai_compatible(cfg)
