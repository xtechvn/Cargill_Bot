# Conversations & Auth API

Topics (left nav) + CMS SSO. Persist in MongoDB when `MONGODB_URI` is set.

## Auth

| Method | Path | Notes |
|---|---|---|
| GET | `/auth/cms?token=&next=` | Verify SSO; set staff cookie (12h) + redirect. Browser (`Accept: text/html`) gets a friendly HTML 401 page on failure (not raw JSON). |
| GET | `/auth/me` | `{authenticated, owner_id, owner_kind, name, roles, mode, cms_login_url}` |
| POST | `/auth/logout` | Clear staff cookie |
| POST | `/auth/dev-login` | Only if `CHATBOT_DEV_LOGIN=true` **and** localhost |

SSO token format (must match CMS): base64url(payload).base64url(HMAC-SHA256). Payload keys order: `v,sub,name,uname,roles,iat,exp,nonce`. Roles are **stored** on session + conversation for later; no tool gating yet.

Driver mode: anonymous signed cookie (`cargill_anon_id`), long-lived.

## Conversations

Ownership: wrong owner → **404** (not 403). Staff/driver lists are mode-separated.

| Method | Path | Body / query |
|---|---|---|
| GET | `/api/conversations` | `mode`, `q`, `cursor`, `limit` |
| POST | `/api/conversations` | `{mode?, title?}` → `{id, title, mode}` |
| GET | `/api/conversations/{id}/messages` | `before_seq`, `limit` |
| PATCH | `/api/conversations/{id}` | `{title}` |
| DELETE | `/api/conversations/{id}` | soft delete |

## Chat

`POST /api/chat` and `/api/chat/stream` accept `conversation_id` (preferred) or `thread_id` (same uuid). Prefer creating the topic lazily on the first message (UI “Hội thoại mới” should not leave empty drafts). Empty topics (`message_count=0`) are omitted from the list. On first user message, if the title is still `Hội thoại mới`, the server sets the title from that message (Markdown stripped, ≤60 chars). On LLM busy/timeout mid-stream the server emits `stream_reset`, one friendly message, and still persists the user turn + busy reply.

## Timestamps

All `created_at` / `updated_at` / `expires_at` are timezone-aware ISO-8601 **UTC ending in `Z`** (e.g. `2026-12-15T15:53:16.123Z`). Never omit the offset — browsers treat naive strings as local time (VN +7).

## Env

| Var | Default | Purpose |
|---|---|---|
| `MONGODB_URI` | unset | Enable Mongo topics + Mongo checkpointer |
| `MONGODB_DB` | `cargill_chatbot` | DB name |
| `CONVERSATION_RETENTION_DAYS` | `30` | TTL bump on activity |
| `CHAT_HISTORY_MAX_MESSAGES` | `20` | LLM context window trim |
| `CHATBOT_SSO_SECRET` | unset | CMS shared SSO secret |
| `CHATBOT_SESSION_SECRET` | dev fallback | Cookie signing |
| `CMS_BASE_URL` | `CMS_API_BASE_URL` | Login link origin |
| `CHATBOT_DEV_LOGIN` | `false` | E2E helper |

## Indexes

- `conversations`: `{owner_id:1, deleted_at:1, updated_at:-1}`; TTL on `expires_at`
- `messages`: `{conversation_id:1, seq:1}` unique; TTL on `expires_at`
- `sso_nonces`: TTL on `expires_at`
- LangGraph checkpoints: TTL 30 days via `langgraph-checkpoint-mongodb`
