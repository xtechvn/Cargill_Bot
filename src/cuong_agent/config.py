"""Cấu hình ứng dụng từ biến môi trường - không hardcode secret."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class ToolAccessLevel(StrEnum):
    """Phân loại quyền công cụ - mặc định yêu cầu duyệt."""

    READ_ONLY = "read_only"
    REQUIRES_APPROVAL = "requires_approval"


class McpTransport(StrEnum):
    STDIO = "stdio"
    STREAMABLE_HTTP = "streamable_http"


class McpServerConfig(BaseModel):
    """Một MCP server trong danh sách cấu hình."""

    name: str
    transport: McpTransport
    # stdio
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    # streamable HTTP
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    # tool name -> access level (thiếu = requires_approval)
    tool_access: dict[str, ToolAccessLevel] = Field(default_factory=dict)


class LlmProvider(StrEnum):
    OPENAI_COMPATIBLE = "openai_compatible"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    XAI = "xai"
    GEMINI = "gemini"
    GROQ = "groq"
    OPENROUTER = "openrouter"
    OLLAMA = "ollama"


class Settings(BaseSettings):
    """Biến môi trường chính."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM - OpenAI-compatible (xAI / Gemini / Groq / OpenRouter / Ollama)
    llm_provider: LlmProvider = LlmProvider.XAI
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.x.ai/v1"
    llm_model: str = "grok-2-latest"
    llm_temperature: float = 0.3
    # None = tự chọn theo provider (tắt parallel cho Ollama/Gemini/Groq)
    llm_parallel_tool_calls: bool | None = None
    # Gemini: mặc định dùng langchain-google-genai (thought_signature).
    # Đặt true để ép OpenAI-compatible base URL (không khuyến nghị Gemini 3).
    gemini_via_openai: bool = False
    # Timeout / retry (giây)
    llm_timeout_s: float = 60.0
    chat_timeout_s: float = 120.0
    llm_max_retries: int = 1

    # Persistence
    checkpoint_backend: Literal["sqlite", "postgres", "mongodb"] = "sqlite"
    sqlite_path: Path = Path("data/checkpoints.sqlite")
    postgres_uri: str | None = None
    audit_log_path: Path = Path("data/audit.jsonl")

    # MongoDB (conversations + optional LangGraph checkpointer). Unset = sqlite/dev.
    mongodb_uri: str | None = None
    mongodb_db: str = "cargill_chatbot"
    conversation_retention_days: int = 30
    # Truncate history sent to LLM (cost/latency bound)
    chat_history_max_messages: int = 20

    # Data source: cms (default) | sqlite (offline demo)
    data_source: Literal["cms", "sqlite"] = "cms"

    # MCP config file - cms mặc định; sqlite dùng config/mcp_servers.sqlite.yaml
    mcp_config_path: Path = Path("config/mcp_servers.yaml")

    # CMS HTTP API (khi data_source=cms)
    cms_api_base_url: str = "http://localhost:5000"
    # Public CMS origin for SSO login link (browser). Falls back to cms_api_base_url.
    cms_base_url: str | None = None
    cms_api_key: SecretStr | None = None  # legacy / future write
    cms_api_read_key: SecretStr | None = None  # staff read
    cms_api_driver_key: SecretStr | None = None  # driver scope
    cms_api_verify_ssl: bool = True
    cms_api_ca_bundle: Path | None = None

    # Auth / SSO (never log these)
    chatbot_session_secret: SecretStr | None = None
    chatbot_sso_secret: SecretStr | None = None
    chatbot_dev_login: bool = False

    # Chat mode: server config - không suy từ lời user
    chat_mode: Literal["driver", "staff"] = "staff"
    enable_write_tools: bool = False  # mặc định tắt; HITL giữ cho sau
    # Múi giờ nghiệp vụ (inject system prompt + lọc RegisterDateOnline)
    business_timezone: str = "Asia/Ho_Chi_Minh"

    # Unanswered questions
    unanswered_db: Path = Path("data/unanswered.sqlite")
    admin_token: SecretStr | None = None

    # Session defaults
    default_auto_approve: bool = False

    # Observability
    log_level: str = "INFO"
    langsmith_tracing: bool = False
    otel_exporter_otlp_endpoint: str | None = None

    # API
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    def resolve_cms_base_url(self) -> str:
        return (self.cms_base_url or self.cms_api_base_url or "http://localhost:5000").rstrip(
            "/"
        )

    def resolve_session_secret(self) -> str:
        """Signing key for httpOnly cookies — never reuse audit/log secrets."""
        if self.chatbot_session_secret is not None:
            return self.chatbot_session_secret.get_secret_value()
        # Dev fallback (tests): stable non-production placeholder
        return "dev-only-session-secret-0123456789abcdef"

    def resolve_sso_secret(self) -> str | None:
        if self.chatbot_sso_secret is None:
            return None
        return self.chatbot_sso_secret.get_secret_value()


def resolve_mcp_config_path(settings: Settings | None = None) -> Path:
    """Chọn file MCP theo DATA_SOURCE (cms mặc định, sqlite = demo offline)."""
    cfg = settings or Settings()
    if cfg.data_source == "sqlite":
        sqlite_path = Path("config/mcp_servers.sqlite.yaml")
        if sqlite_path.exists():
            return sqlite_path
    return cfg.mcp_config_path


def load_mcp_servers(path: Path | None = None) -> list[McpServerConfig]:
    """Đọc danh sách MCP server từ YAML."""
    cfg_path = path or resolve_mcp_config_path()
    if not cfg_path.exists():
        return []
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    servers = raw.get("servers", [])
    return [McpServerConfig.model_validate(item) for item in servers]


def default_system_prompt() -> str:
    from cuong_agent.cms.stages import stage_prompt_block

    return (
        "Bạn là trợ lý của anh Cường cho CMS luồng xe Cargill Bình Dương "
        "(nhà máy cám). Trả lời mặc định bằng tiếng Việt, rõ ràng và ngắn gọn; "
        "nếu người dùng viết ngôn ngữ khác thì theo ngôn ngữ đó. "
        "Dùng tool để tra cứu xe theo biển số/bước luồng, xem thống kê ngày, "
        "board máng, ngoại lệ cân, đăng kiểm sắp hết hạn, OBD ngày. "
        f"{stage_prompt_block()} "
        "Không thao tác máng (type 4/6) qua chatbot - hướng dẫn dùng UI CMS. "
        "Nếu ENABLE_WRITE_TOOLS bật và tool ghi được đăng ký, hệ thống xin duyệt trước khi chạy. "
        "Nếu không trả lời được từ tool, nói lịch sự rằng đã ghi nhận câu hỏi."
    )
