"""Conversation repository (memory) — ownership, seq, TTL fields."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cuong_agent.conversations.memory import MemoryConversationRepository
from cuong_agent.conversations.titles import title_from_first_message


@pytest.mark.asyncio
async def test_ownership_isolation() -> None:
    repo = MemoryConversationRepository()
    a = await repo.create_conversation(
        conversation_id="c-a",
        owner_id="user-a",
        owner_kind="cms",
        mode="staff",
        title="A",
        owner_roles=["ADMIN"],
    )
    assert a.owner_roles == ["ADMIN"]
    assert await repo.get_conversation("c-a", owner_id="user-b") is None
    assert await repo.rename_conversation("c-a", owner_id="user-b", title="hack") is None
    assert await repo.soft_delete_conversation("c-a", owner_id="user-b") is False
    ok = await repo.get_conversation("c-a", owner_id="user-a")
    assert ok is not None and ok.title == "A"


@pytest.mark.asyncio
async def test_seq_strictly_increasing_and_ttl_set() -> None:
    repo = MemoryConversationRepository()
    await repo.create_conversation(
        conversation_id="c1",
        owner_id="u1",
        owner_kind="anon",
        mode="driver",
        title="T",
    )
    m1 = await repo.append_message(
        conversation_id="c1", owner_id="u1", role="user", text="xin chào"
    )
    m2 = await repo.append_message(
        conversation_id="c1", owner_id="u1", role="assistant", text="chào bạn"
    )
    assert m1.seq == 1 and m2.seq == 2
    assert m2.seq > m1.seq
    assert m1.expires_at is not None and m2.expires_at is not None
    conv = await repo.get_conversation("c1", owner_id="u1")
    assert conv is not None
    assert conv.expires_at is not None
    assert conv.message_count == 2


@pytest.mark.asyncio
async def test_soft_delete_hides() -> None:
    repo = MemoryConversationRepository()
    await repo.create_conversation(
        conversation_id="c1",
        owner_id="u1",
        owner_kind="cms",
        mode="staff",
        title="X",
    )
    assert await repo.soft_delete_conversation("c1", owner_id="u1")
    assert await repo.get_conversation("c1", owner_id="u1") is None


def test_title_from_first_message() -> None:
    assert title_from_first_message("  xe 30G  ") == "xe 30G"
    long = "a" * 80
    t = title_from_first_message(long, max_chars=60)
    assert len(t) <= 60
    assert t.endswith("…")


@given(st.text(min_size=1, max_size=40), st.text(min_size=1, max_size=40))
def test_property_titles_bounded(a: str, b: str) -> None:
    t = title_from_first_message(a + b, max_chars=60)
    assert 1 <= len(t) <= 60
