"""Integration against real mongod (skip if unavailable)."""

from __future__ import annotations

import os
import uuid

import pytest

pytest.importorskip("motor")
pytest.importorskip("pymongo")

MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://127.0.0.1:27017")
DB_NAME = f"cargill_test_{uuid.uuid4().hex[:8]}"


def _mongo_up() -> bool:
    try:
        from pymongo import MongoClient

        MongoClient(MONGODB_URI, serverSelectionTimeoutMS=800).admin.command("ping")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _mongo_up(), reason="mongod not available")


@pytest.fixture
async def repo():
    from motor.motor_asyncio import AsyncIOMotorClient

    from cuong_agent.conversations.mongo import MongoConversationRepository

    client = AsyncIOMotorClient(MONGODB_URI)
    db = client[DB_NAME]
    r = MongoConversationRepository(db, retention_days=30)
    await r.ensure_indexes()
    yield r
    await client.drop_database(DB_NAME)
    client.close()


@pytest.mark.asyncio
async def test_mongo_ownership_and_messages(repo) -> None:
    cid = str(uuid.uuid4())
    await repo.create_conversation(
        conversation_id=cid,
        owner_id="owner-1",
        owner_kind="cms",
        mode="staff",
        title="Stats",
        owner_roles=["ADMIN"],
    )
    assert await repo.get_conversation(cid, owner_id="other") is None
    m1 = await repo.append_message(
        conversation_id=cid, owner_id="owner-1", role="user", text="hôm nay bao nhiêu xe?"
    )
    m2 = await repo.append_message(
        conversation_id=cid, owner_id="owner-1", role="assistant", text="Có 10 xe."
    )
    assert m1.seq == 1 and m2.seq == 2
    msgs, has_more = await repo.list_messages(
        conversation_id=cid, owner_id="owner-1", limit=10
    )
    assert not has_more
    assert [m.seq for m in msgs] == [1, 2]
    with pytest.raises(KeyError):
        await repo.list_messages(conversation_id=cid, owner_id="other")


@pytest.mark.asyncio
async def test_mongo_list_cursor(repo) -> None:
    for i in range(5):
        await repo.create_conversation(
            conversation_id=f"c-{i}",
            owner_id="o",
            owner_kind="cms",
            mode="staff",
            title=f"T{i}",
        )
    page1, cur = await repo.list_conversations(owner_id="o", mode="staff", limit=2)
    assert len(page1) == 2 and cur
    page2, _cur2 = await repo.list_conversations(
        owner_id="o", mode="staff", limit=2, cursor=cur
    )
    assert len(page2) == 2
    ids = {c.id for c in page1 + page2}
    assert len(ids) == 4
