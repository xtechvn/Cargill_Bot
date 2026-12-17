"""Bảo vệ URL / markdown link / code span / HTML khỏi sanitizer & lint."""

from __future__ import annotations

import re
from collections.abc import Callable

# URL, markdown link target, inline/fenced code, HTML tags (kèm attribute).
_PROTECTED = re.compile(
    r"(?P<url>https?://[^\s<>\]\)\"']+)"
    r"|(?P<mdlink>\[[^\]]*\]\((?P<mdurl>[^)]+)\))"
    r"|(?P<code>`[^`]+`)"
    r"|(?P<fence>```[\s\S]*?```)"
    r"|(?P<html></?[a-zA-Z][^>]*>)",
    re.IGNORECASE,
)


def iter_unprotected_spans(text: str) -> list[tuple[int, int]]:
    """Các khoảng [start, end) không nằm trong vùng bảo vệ."""
    if not text:
        return []
    spans: list[tuple[int, int]] = []
    cursor = 0
    for m in _PROTECTED.finditer(text):
        if m.start() > cursor:
            spans.append((cursor, m.start()))
        cursor = m.end()
    if cursor < len(text):
        spans.append((cursor, len(text)))
    return spans


def map_unprotected(text: str, transform: Callable[[str], str]) -> str:
    """Chỉ áp transform lên phần không được bảo vệ; giữ nguyên URL/code/HTML."""
    if not text:
        return text
    parts: list[str] = []
    cursor = 0
    for m in _PROTECTED.finditer(text):
        if m.start() > cursor:
            parts.append(transform(text[cursor : m.start()]))
        parts.append(m.group(0))
        cursor = m.end()
    if cursor < len(text):
        parts.append(transform(text[cursor:]))
    return "".join(parts)


def unprotected_search(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    for start, end in iter_unprotected_spans(text):
        m = pattern.search(text, start, end)
        if m:
            return m
    return None


def unprotected_finditer(pattern: re.Pattern[str], text: str) -> list[re.Match[str]]:
    out: list[re.Match[str]] = []
    for start, end in iter_unprotected_spans(text):
        out.extend(pattern.finditer(text, start, end))
    return out


def collect_urls(text: str) -> list[str]:
    """Mọi URL (trần hoặc trong markdown/HTML src|href) trong câu trả lời."""
    if not text:
        return []
    found: list[str] = []
    for m in _PROTECTED.finditer(text):
        if m.group("url"):
            found.append(m.group("url"))
        elif m.group("mdurl"):
            found.append(m.group("mdurl"))
        elif m.group("html"):
            for attr in re.finditer(
                r"""(?:href|src)\s*=\s*["']([^"']+)["']""",
                m.group("html"),
                re.IGNORECASE,
            ):
                found.append(attr.group(1))
    # Dedupe preserve order
    seen: set[str] = set()
    out: list[str] = []
    for u in found:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out
