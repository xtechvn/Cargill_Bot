# Trợ lý Cường — LangGraph + CMS luồng xe Cargill Bình Dương

Chatbot **LangGraph (Python)** nối tới CMS C# qua HTTP API `/api/chatbot` (MCP tools).  
Trả lời mặc định **tiếng Việt**. Mặc định **read-only** (`ENABLE_WRITE_TOOLS=false`). Write tools (HITL) giữ trong code nhưng không đăng ký với model khi tắt.

Hai mode theo **server config** (`CHAT_MODE=driver|staff`), không theo lời user: tài xế chỉ `driver/*`+`info/*`; nhân viên mọi GET staff.

Contract API: [`docs/chatbot-api.md`](docs/chatbot-api.md). Đổi LLM: [`docs/doi-llm.md`](docs/doi-llm.md). Tool schema: [`docs/tools.md`](docs/tools.md).

## Chạy trên Windows (PowerShell)

Thư mục đích gợi ý: `F:\PROJECT\LANGCHAIN_LANGGRAPH\CHATBOT_CARGILL`

```powershell
# Cài uv: https://docs.astral.sh/uv/getting-started/installation/
cd F:\PROJECT\LANGCHAIN_LANGGRAPH\CHATBOT_CARGILL

uv sync --all-extras
Copy-Item .env.example .env
# Sửa .env: CMS_API_*, CHAT_MODE, LLM_API_KEY, ADMIN_TOKEN

.\scripts\check.ps1      # format + lint + types + tests (có thể sửa file)
.\scripts\doctor.ps1     # chỉ đọc: .env set/empty, CMS, LLM timing
.\scripts\serve.ps1      # Web UI http://127.0.0.1:8000 (SSE /api/chat/stream)
.\scripts\chat.ps1       # CLI
.\scripts\evals.ps1
.\scripts\weekly-report.ps1 -From 2026-12-01T00:00:00+00:00 -To 2026-12-08T00:00:00+00:00

# Live e2e (tuỳ chọn — Gemini + CMS thật):
# $env:RUN_LIVE_E2E="1"; uv run pytest -m live -q
```

> Script `.ps1` lưu **UTF-8 with BOM** để PowerShell 5 đọc đúng tiếng Việt.

Tương đương không cần Make:

```powershell
uv run python scripts/check.py
uv run cuong-agent doctor
uv run cuong-agent serve
uv run cuong-agent chat
```

## Linux / macOS

```bash
uv sync --all-extras
cp .env.example .env
make check
uv run cuong-agent serve
```

## Trỏ chatbot vào CMS

| Biến môi trường | Ý nghĩa |
|---|---|
| `DATA_SOURCE` | `cms` (mặc định) hoặc `sqlite` (demo offline) |
| `CMS_API_BASE_URL` | Dev: `https://localhost:64005` · Prod: `http://be.cargillbinhduong.vn` |
| `CHAT_MODE` | `staff` (mặc định) hoặc `driver` — chọn bằng config/route |
| `ENABLE_WRITE_TOOLS` | `false` mặc định — write tools không bind vào model |
| `CMS_API_KEY` | Legacy / future **write** key |
| `CMS_API_READ_KEY` | Key **read** staff |
| `CMS_API_DRIVER_KEY` | Key scope **driver** (`driver/*`, `info/*`) |
| `ADMIN_TOKEN` | Bảo vệ `GET /admin/unanswered/report` |
| `UNANSWERED_DB` | SQLite câu hỏi chưa trả lời (`data/unanswered.sqlite`) |
| `CMS_API_HEADER_NAME` | Mặc định `X-Api-Key` |
| `CMS_API_VERIFY_SSL` | Mặc định `true`. Chỉ `false` khi dev localhost với cert ASP.NET tự ký |
| `CMS_API_CA_BUNDLE` | (Tuỳ chọn) đường dẫn file CA/cert — ưu tiên hơn tắt verify |
| `MCP_CONFIG_PATH` | Mặc định `config/mcp_servers.yaml` |

Ví dụ PowerShell khi test CMS local (cert tự ký):

```powershell
$env:CMS_API_BASE_URL="https://localhost:64005"
$env:CMS_API_VERIFY_SSL="false"   # chỉ localhost/dev — production để true hoặc dùng CA_BUNDLE
$env:CMS_API_KEY="..."
```

Các biến `CMS_API_*` (gồm VERIFY_SSL / CA_BUNDLE) được inject vào subprocess MCP `cms_server`.

### Phía CMS (`appsettings`)

Cấu hình section `ChatbotApi` (xem `WEB.CMS/appsettings.Chatbot.example.json` trên repo CMS):

- `ChatbotApi:Keys[]` — `Key`, `Permissions: ["read"]` hoặc `["read","write"]`, `IsEnabled`
- `ChatbotApi:HeaderName` — khớp `CMS_API_HEADER_NAME`
- Swagger: `/swagger/chatbot` · OpenAPI: `/swagger/chatbot/swagger.json`

Key chatbot **tách** khỏi `RegistrationConsumer:ApiKey` (n8n).

### Offline / demo SQLite

```powershell
$env:DATA_SOURCE="sqlite"
$env:MCP_CONFIG_PATH="config/mcp_servers.sqlite.yaml"
uv run cuong-agent serve
```

## LLM miễn phí / rẻ để test (OpenAI-compatible + tool calling)

Đặt `LLM_PROVIDER` + `LLM_API_KEY` (+ `LLM_MODEL` nếu muốn). Preset đầy đủ nằm trong `.env.example`.

| Provider | `LLM_PROVIDER` | Base URL | Model gợi ý (có tool calling) |
|---|---|---|---|
| Google Gemini | `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.0-flash` |
| Groq | `groq` | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| OpenRouter | `openrouter` | `https://openrouter.ai/api/v1` | `google/gemini-2.0-flash-001` |
| Ollama (local) | `ollama` | `http://localhost:11434/v1` | `qwen2.5:7b` (không cần key) |
| xAI Grok | `xai` | `https://api.x.ai/v1` | `grok-2-latest` |

- Ollama: để trống `LLM_API_KEY` — client dùng placeholder nội bộ.  
- Gemini / Groq / Ollama: mặc định tắt `parallel_tool_calls` để ổn định hơn (ghi đè bằng `LLM_PARALLEL_TOOL_CALLS=true|false`).  
- OpenRouter: gửi thêm header Referer/Title theo khuyến nghị của họ.

## MCP tools (CMS)

Danh sách đầy đủ + JSON schema: [`docs/tools.md`](docs/tools.md) (sinh từ code).

**Driver:** `get_my_vehicle`, `get_queue_position`, `get_call_status`, `get_driver_inspection`, `get_registration_rules`.

**Staff read:** `list_vehicles`, `get_vehicle` (OBD + weigh approval), `get_vehicle_by_plate`, `list_vehicles_by_stage`, `get_trough_weights`, `get_stats_summary`, `get_counts_by_stage`, `list_lookup_types`, `get_lookup`, `get_troughs_board`, `get_weighing_exceptions`, `get_inspections_expiring`, `get_obd_daily`.

**Write (chỉ khi `ENABLE_WRITE_TOOLS=true`):** `register_vehicle`, `update_vehicle_status`, `update_vehicle_notes` → HITL duyệt.

Stages: `registered` → `factory` → `processing` → `call_scale` → `weighed_in` → `trough` → `weighed_out`.

## Mô hình quyền

- Tool đánh dấu `read_only` trong `config/mcp_servers.yaml` → chạy tự động  
- Còn lại / write → LangGraph `interrupt` → UI approve / reject / edit args  
- `auto_approve` session: người dùng chủ động bật (không mặc định)  
- Bất biến: write không chạy thiếu sự kiện duyệt (`ApprovalGate` + tests)

## Nhúng chatbot vào UI CMS (ghi chú thiết kế — chưa implement)

1. **Iframe / widget JS** trong layout CMS gọi HTTP API chatbot (`/api/chat`, `/api/resume`) trên cùng host hoặc CORS có kiểm soát.  
2. CMS **đăng nhập sẵn** — widget nhận identity người dùng (user / claims) qua postMessage hoặc short-lived token do CMS mint; chatbot API ghi `actor` vào audit.  
3. Không dùng cookie CMS cho `/api/chatbot` (API key server-side). Widget chỉ nói chuyện với **backend chatbot**, backend giữ `CMS_API_KEY`.  
4. Duyệt ghi: hiện card approve trong widget (reuse payload interrupt).  
5. Deep-link: CMS mở chat với context `vehicleId` / biển số sẵn trong system prompt turn đầu.

## Kiểm thử

```powershell
.\scripts\check.ps1
.\scripts\evals.ps1
```

- Contract tests (`respx`) từ sample JSON trong `tests/contract/fixtures/`  
- Integration: write CMS tool không execute trước khi approve  
- Evals: câu hỏi tiếng Việt domain luồng xe

## Docker

```bash
docker build -t cuong-agent .
docker run --rm -p 8000:8000 \
  -e CMS_API_BASE_URL=https://cms.example \
  -e CMS_API_KEY=... \
  -e LLM_API_KEY=... \
  cuong-agent
```
