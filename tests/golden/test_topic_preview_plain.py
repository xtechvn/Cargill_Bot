"""Golden: topic preview/title never keep Markdown markers (incl. tables)."""

from __future__ import annotations

import pytest

from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.conversations.plain_text import is_clean_preview, strip_markdown_plain
from cuong_agent.conversations.titles import title_from_first_message

_COUNT_TABLE = (
    "**Hôm nay (15/12/2026): 2 lượt đăng ký, 2 xe khác nhau**\n\n"
    "| Biển số | Giờ đăng ký | Bước |\n"
    "| --- | --- | --- |\n"
    "| 30E45333 | 08:00:00 | Đã vào nhà máy |\n"
    "| 61C12345 | 09:15:00 | Đã cân ra |\n\n"
    "_Tính theo giờ đăng ký từ 00:00 đến 23:59 ngày 15/12/2026_"
)

_TABLE_ONLY = (
    "| Biển số | Giờ đăng ký | Bước |\n"
    "| --- | --- | --- |\n"
    "| 30E45333 | 08:00:00 | Đã vào nhà máy |\n"
)


@pytest.mark.parametrize(
    ("raw", "expect"),
    [
        ("**Xe 30G57371** - Bước Đã vào nhà máy", "Xe 30G57371 - Bước Đã vào nhà máy"),
        ("# Tiêu đề\n- item one", "Tiêu đề item one"),
        ("xem [audio](https://x/a.mp3) nhé", "xem audio nhé"),
        ("dùng `plate` thôi", "dùng plate thôi"),
        ("*nghiêng* và __đậm__", "nghiêng và đậm"),
        (
            _COUNT_TABLE,
            "Hôm nay (15/12/2026): 2 lượt đăng ký, 2 xe khác nhau",
        ),
        (_TABLE_ONLY, "Bảng: 30E45333, 08:00:00, Đã vào nhà máy"),
    ],
)
def test_strip_markdown_golden(raw: str, expect: str) -> None:
    out = strip_markdown_plain(raw)
    assert out == expect
    assert is_clean_preview(out)
    for bad in ("|", "---", "*", "#", "`"):
        assert bad not in out


def test_title_strips_markdown() -> None:
    t = title_from_first_message("**Xe 30G57371** đang ở đâu?")
    assert t == "Xe 30G57371 đang ở đâu?"
    assert is_clean_preview(t)


def test_title_from_table_message_is_clean() -> None:
    t = title_from_first_message(_COUNT_TABLE, max_chars=60)
    assert is_clean_preview(t)
    assert "|" not in t
    assert "---" not in t
    assert "Hôm nay" in t


@pytest.mark.asyncio
async def test_memory_preview_stripped_on_save() -> None:
    repo = MemoryConversationRepository()
    await repo.create_conversation(
        conversation_id="c1",
        owner_id="u",
        owner_kind="cms",
        mode="staff",
        title="t",
    )
    await repo.append_message(
        conversation_id="c1",
        owner_id="u",
        role="assistant",
        text="**Xe 30G57371** - Bước **Đã vào nhà máy**",
    )
    conv = await repo.get_conversation("c1", owner_id="u")
    assert conv is not None
    assert is_clean_preview(conv.last_message_preview)
    assert "*" not in conv.last_message_preview
    assert "Xe 30G57371" in conv.last_message_preview


@pytest.mark.asyncio
async def test_memory_preview_drops_table_markup() -> None:
    repo = MemoryConversationRepository()
    await repo.create_conversation(
        conversation_id="c2",
        owner_id="u",
        owner_kind="cms",
        mode="staff",
        title="t",
    )
    await repo.append_message(
        conversation_id="c2",
        owner_id="u",
        role="assistant",
        text=_COUNT_TABLE,
    )
    conv = await repo.get_conversation("c2", owner_id="u")
    assert conv is not None
    preview = conv.last_message_preview
    assert is_clean_preview(preview)
    for bad in ("|", "---", "*", "#", "`"):
        assert bad not in preview
    assert "Hôm nay" in preview
    assert "Biển số" not in preview
