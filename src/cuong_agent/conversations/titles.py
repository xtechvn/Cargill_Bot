"""Title from first user question — no LLM; plain text only."""

from __future__ import annotations

from cuong_agent.conversations.plain_text import strip_markdown_plain


def title_from_first_message(text: str, *, max_chars: int = 60) -> str:
    raw = strip_markdown_plain(text, max_chars=max_chars)
    if not raw:
        return "Hội thoại mới"
    return raw
