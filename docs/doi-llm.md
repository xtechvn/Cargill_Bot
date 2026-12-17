# Đổi LLM provider — hướng dẫn (tiếng Việt)

Tài liệu này giúp chuyển model/provider mà **không phá** tool calling, evals và audit.

## 1. Kiến trúc tổng quan

```
User → FastAPI (/api/chat|/api/chat/stream) → LangGraph (agent ↔ tools)
                              ├─ System prompt theo CHAT_MODE (driver|staff)
                              ├─ LLM (ChatGoogleGenerativeAI | ChatOpenAI | ChatAnthropic)
                              ├─ AsyncSqliteSaver / AsyncPostgresSaver (checkpointer)
                              └─ MCP tools → CMS HTTP /api/chatbot (X-Api-Key)
```

- **Provider config:** `src/cuong_agent/config.py` + `src/cuong_agent/llm.py`.
- **Gemini thought_signature:** `src/cuong_agent/llm_gemini.py` (round-trip khi dùng OpenAI-compat).
- **System prompts:** `cuong_agent.modes.system_prompt_for_mode`.
- **Tool contracts:** [`docs/tools.md`](tools.md) (sinh từ code).
- **CMS contract:** [`docs/chatbot-api.md`](chatbot-api.md).

## 2. Biến môi trường LLM

| Biến | Ý nghĩa |
|---|---|
| `LLM_PROVIDER` | Một trong các giá trị dưới |
| `LLM_API_KEY` | Secret — không commit |
| `LLM_BASE_URL` | OpenAI-compatible base (bỏ qua với Gemini native / Anthropic) |
| `LLM_MODEL` | Tên model |
| `LLM_TEMPERATURE` | Mặc định `0.3` |
| `LLM_PARALLEL_TOOL_CALLS` | `true`/`false`; trống = tự chọn |
| `GEMINI_VIA_OPENAI` | `true` = ép Gemini qua OpenAI-compat (không khuyến nghị Gemini 3) |
| `LLM_TIMEOUT_S` | Timeout mỗi lần gọi LLM (mặc định 60) |
| `CHAT_TIMEOUT_S` | Timeout cả request chat (mặc định 120) |
| `LLM_MAX_RETRIES` | Số retry SDK (mặc định 1) |

### Giá trị `LLM_PROVIDER`

| Value | Cách nối | Model gợi ý | Ghi chú |
|---|---|---|---|
| `xai` | OpenAI-compat | `grok-2-latest` | Mặc định dự án |
| `openai` | OpenAI-compat | `gpt-4o-mini` | Chính thức |
| `openai_compatible` | `LLM_BASE_URL` | tùy | Generic |
| `anthropic` | SDK Anthropic | Claude | Không dùng base_url OpenAI |
| `gemini` | **Native** `ChatGoogleGenerativeAI` | **`gemini-2.5-flash`** (nhanh ~1s) | Giữ `thought_signature`; tránh ép OpenAI-compat với Gemini 3 |
| `groq` | OpenAI-compat | `llama-3.3-70b-versatile` | Free tier; rate limit |
| `openrouter` | OpenAI-compat | `google/gemini-2.0-flash-001` | Header Referer/Title |
| `ollama` | OpenAI-compat | `qwen2.5:7b` | Key placeholder |

### Gemini — lưu ý đo thực tế

| Model | Latency (đo) | Ghi chú |
|---|---|---|
| `gemini-2.5-flash` | ~0.9–1.3 s (plain + tools) | **Khuyến nghị** cho chatbot |
| `gemini-3.8-flash` / Gemini 3 | ~46–114 s (free tier) | Chậm; OpenAI-compat dễ lỗi `thought_signature` |
| `gemini-flash-latest` | 503 | Không ổn định |

Đặt `LLM_PROVIDER=gemini` + `LLM_MODEL=gemini-2.5-flash` (không cần `LLM_BASE_URL`). Chỉ bật `GEMINI_VIA_OPENAI=true` khi cố ý test endpoint OpenAI-compat — khi đó code cố gắng echo `thought_signature` trong `additional_kwargs`.

## 3. Tool contracts

```powershell
uv run python -m cuong_agent.tools_catalog -o docs/tools.md
uv run python -m cuong_agent.tools_catalog --check
```

- `CHAT_MODE=driver` → 5 tool tài xế
- `CHAT_MODE=staff` → toàn bộ tool đọc CMS (gồm weights + `get_vehicle_audio`); write chỉ khi `ENABLE_WRITE_TOOLS=true`
- `ENABLE_WRITE_TOOLS=false` → không bind write tools

## 4. System prompt

| Mode | Nguồn |
|---|---|
| staff | `default_system_prompt()` + phụ đề staff |
| driver | Prompt tài xế (biển + 4 số cuối SĐT) |

## 5. Caveat theo provider

| Chủ đề | Chi tiết |
|---|---|
| thought_signature | Gemini 3 + OpenAI-compat: ChatOpenAI làm mất signature → 400. Dùng native hoặc helper `llm_gemini`. |
| Parallel tool calls | Gemini / Groq / Ollama: mặc định tắt |
| Timeout | `LLM_TIMEOUT_S` / `CHAT_TIMEOUT_S` — UI hiện lỗi tiếng Việt, không treo nút Gửi |
| Free-tier | Rate limit 429 → mã `LLM_RATE_LIMIT` |

## 6. Checklist trước khi đổi provider

1. `uv sync --all-extras`
2. Cập nhật `.env` (`LLM_PROVIDER`, key, model) — **không** commit `.env`
3. `uv run cuong-agent doctor` (env set/empty, CMS health, LLM tool round-trip + timing)
4. `uv run python -m cuong_agent.tools_catalog --check`
5. `.\scripts\check.ps1` rồi `.\scripts\evals.ps1`
6. Ngưỡng eval scripted: **100%** cases trong `evals/cases.yaml`
7. So sánh provider: `uv run python scripts/compare_providers.py --a xai --b groq`
8. Live (tuỳ chọn): `$env:RUN_LIVE_E2E="1"; uv run pytest -m live -q`

## 7. Unanswered + báo cáo tuần

```powershell
.\scripts\weekly-report.ps1 -From 2026-12-01T00:00:00+00:00 -To 2026-12-08T00:00:00+00:00 -Out report.md
```

HTTP: `GET /admin/unanswered/report?from=&to=` header `X-Admin-Token`.
