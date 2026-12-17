"""Strip Markdown for topic titles/previews — plain text only."""

from __future__ import annotations

import re

_WS = re.compile(r"\s+")
_CODE_FENCE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE = re.compile(r"`([^`]+)`")
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_BOLD_ITALIC = re.compile(r"(\*\*\*|___|\*\*|__|\*|_)(.*?)\1")
_STRIKE = re.compile(r"~~(.*?)~~")
_LIST_MARK = re.compile(r"^[\s]*([-*+]|\d+\.)\s+", re.MULTILINE)
_BLOCKQUOTE = re.compile(r"^>\s?", re.MULTILINE)
_HR = re.compile(r"^(\s*[-*_]\s*){3,}$", re.MULTILINE)
_TABLE_SEP_CELL = re.compile(r"^:?-{3,}:?$")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")


def _is_table_separator(line: str) -> bool:
    s = line.strip()
    if not s or "|" not in s:
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(_TABLE_SEP_CELL.match(c or "") for c in cells)


def _is_table_row(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    if _is_table_separator(s):
        return True
    return s.startswith("|") or s.endswith("|") or s.count("|") >= 2


def _table_cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _strip_inline_markdown(raw: str) -> str:
    """Remove inline/block Markdown markers from a fragment (may be multi-line)."""
    raw = _CODE_FENCE.sub(" ", raw)
    raw = _INLINE_CODE.sub(r"\1", raw)
    raw = _IMAGE.sub(r"\1", raw)
    raw = _LINK.sub(r"\1", raw)
    raw = _HEADING.sub("", raw)
    raw = _BLOCKQUOTE.sub("", raw)
    raw = _HR.sub(" ", raw)
    raw = _LIST_MARK.sub("", raw)
    for _ in range(3):
        nxt = _BOLD_ITALIC.sub(r"\2", raw)
        nxt = _STRIKE.sub(r"\1", nxt)
        if nxt == raw:
            break
        raw = nxt
    raw = raw.replace("**", "").replace("__", "").replace("`", "")
    raw = re.sub(r"(?<!\w)\*(?!\w)", "", raw)
    raw = re.sub(r"#+", " ", raw)
    # Never leave table markup in titles/previews
    raw = raw.replace("|", " ")
    raw = re.sub(r"-{3,}", " ", raw)
    return raw


def _first_sentence(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    parts = _SENTENCE_SPLIT.split(s, maxsplit=1)
    return (parts[0] if parts else s).strip()


def _preview_from_markdown_structure(text: str) -> str:
    """
    Prefer the first non-table sentence; if the body is only a table,
    use ``Bảng:`` + first data row values.
    """
    lines = (text or "").splitlines()
    pre: list[str] = []
    data_rows: list[list[str]] = []
    post: list[str] = []
    seen_sep = False
    header: list[str] | None = None
    in_table = False

    for ln in lines:
        if _is_table_separator(ln):
            seen_sep = True
            in_table = True
            continue
        if _is_table_row(ln):
            cells = _table_cells(ln)
            if not seen_sep and header is None:
                header = cells
                in_table = True
                continue
            if header is not None and cells == header and not data_rows:
                continue
            data_rows.append(cells)
            in_table = True
            continue
        if in_table and (seen_sep or data_rows or header is not None):
            in_table = False
        if not seen_sep and header is None and not data_rows:
            pre.append(ln)
        else:
            post.append(ln)

    lead_raw = _strip_inline_markdown("\n".join(pre))
    lead = _WS.sub(" ", lead_raw).strip(" \t\n\r-•")
    if lead:
        return _first_sentence(lead)

    if data_rows:
        vals = [c for c in data_rows[0] if c and c != "-"]
        if vals:
            joined = _WS.sub(" ", _strip_inline_markdown(", ".join(vals))).strip()
            return f"Bảng: {joined}" if joined else "Bảng"
        return "Bảng"

    post_raw = _strip_inline_markdown("\n".join(post) if post else (text or ""))
    return _WS.sub(" ", post_raw).strip(" \t\n\r-•")


def strip_markdown_plain(text: str, *, max_chars: int | None = None) -> str:
    """
    Convert Markdown-ish text to a single-line plain preview/title.

    Drops table separator rows and pipes; prefers the first non-table sentence.
    Table-only bodies become ``Bảng:`` + first row values.
    Never leaves *, #, `, |, ---, or markdown link syntax.
    """
    raw = _preview_from_markdown_structure(text or "")
    raw = _WS.sub(" ", raw).strip(" \t\n\r-•")
    if max_chars is not None and len(raw) > max_chars:
        cut = raw[: max_chars - 1].rstrip(" ,.;:")
        raw = f"{cut}…"
    return raw


def is_clean_preview(text: str) -> bool:
    """True if preview has no Markdown markers the UI must never show."""
    s = text or ""
    if any(ch in s for ch in "*#`|"):
        return False
    if "---" in s:
        return False
    if re.search(r"\[[^\]]*\]\([^)]*\)", s):
        return False
    return not re.match(r"^\s*-\s+", s)
