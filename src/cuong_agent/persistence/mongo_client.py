"""Shared Motor client lifecycle."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from cuong_agent.config import Settings
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.mongo")


@asynccontextmanager
async def open_mongo_db(settings: Settings) -> AsyncIterator[Any | None]:
    """Yield Motor database when MONGODB_URI set; else None (sqlite/dev)."""
    uri = (settings.mongodb_uri or "").strip()
    if not uri:
        log.info("mongodb_disabled_sqlite_fallback")
        yield None
        return
    from motor.motor_asyncio import AsyncIOMotorClient

    client: Any = AsyncIOMotorClient(uri)
    try:
        db = client[settings.mongodb_db]
        await client.admin.command("ping")
        log.info("mongodb_connected", db=settings.mongodb_db)
        yield db
    finally:
        client.close()
