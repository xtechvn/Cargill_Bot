"""Title from first user message + ISO-Z timestamps."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.conversations.models import DEFAULT_TITLE, ConversationListItem
from cuong_agent.conversations.timefmt import iso_z


@pytest.mark.asyncio
async def test_first_user_message_sets_title() -> None:
    repo = MemoryConversationRepository()
    await repo.create_conversation(
        conversation_id="c1",
        owner_id="u",
        owner_kind="cms",
        mode="staff",
        title=DEFAULT_TITLE,
    )
    await repo.append_message(
        conversation_id="c1",
        owner_id="u",
        role="user",
        text="**Xe 30G57371** đang ở bước nào?",
    )
    conv = await repo.get_conversation("c1", owner_id="u")
    assert conv is not None
    assert conv.title == "Xe 30G57371 đang ở bước nào?"
    assert "*" not in conv.title


@pytest.mark.asyncio
async def test_renamed_title_not_overwritten() -> None:
    repo = MemoryConversationRepository()
    await repo.create_conversation(
        conversation_id="c1",
        owner_id="u",
        owner_kind="cms",
        mode="staff",
        title="Đã đặt tên",
    )
    await repo.append_message(
        conversation_id="c1", owner_id="u", role="user", text="câu hỏi khác"
    )
    conv = await repo.get_conversation("c1", owner_id="u")
    assert conv is not None
    assert conv.title == "Đã đặt tên"


def test_iso_z_always_has_z() -> None:
    naive = datetime(2026, 12, 15, 15, 53, 16, 123000)
    s = iso_z(naive)
    assert s.endswith("Z")
    assert "+00:00" not in s
    assert "2026-12-15T15:53:16" in s

    aware = datetime(2026, 12, 15, 22, 53, 16, tzinfo=UTC)
    s2 = iso_z(aware)
    assert s2.endswith("Z")


def test_list_item_json_uses_z() -> None:
    item = ConversationListItem(
        id="x",
        title="t",
        updated_at=datetime(2026, 12, 15, 15, 53, 16, tzinfo=UTC),
        created_at=datetime(2026, 12, 15, 15, 50, 0, tzinfo=UTC),
        last_message_preview="p",
        message_count=1,
        mode="staff",
        group="today",
    )
    payload = json.loads(item.model_dump_json())
    assert payload["updated_at"].endswith("Z")
    assert payload["created_at"].endswith("Z")
