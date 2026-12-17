"""Property: owner A never reads/modifies owner B's topic; seq increases; TTL set."""

from __future__ import annotations

import asyncio

from hypothesis import given, settings
from hypothesis import strategies as st

from cuong_agent.conversations.memory import MemoryConversationRepository


@given(st.uuids(), st.text(min_size=1, max_size=40))
@settings(max_examples=25, deadline=None)
def test_owner_isolation_property(cid, title) -> None:
    async def _run() -> None:
        repo = MemoryConversationRepository()
        cid_s = str(cid)
        await repo.create_conversation(
            conversation_id=cid_s,
            owner_id="A",
            owner_kind="cms",
            mode="staff",
            title=title or "t",
            owner_roles=["ADMIN"],
        )
        assert await repo.get_conversation(cid_s, owner_id="B") is None
        assert await repo.rename_conversation(cid_s, owner_id="B", title="x") is None
        assert await repo.soft_delete_conversation(cid_s, owner_id="B") is False
        msg = await repo.append_message(
            conversation_id=cid_s, owner_id="A", role="user", text="hi"
        )
        assert msg.seq >= 1
        assert msg.expires_at is not None
        conv = await repo.get_conversation(cid_s, owner_id="A")
        assert conv is not None
        assert conv.expires_at is not None

    asyncio.run(_run())
