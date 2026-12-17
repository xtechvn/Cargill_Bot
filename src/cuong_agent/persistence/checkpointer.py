"""LangGraph checkpointer — MongoDB (preferred) / AsyncSqlite / AsyncPostgres."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from cuong_agent.config import Settings
from cuong_agent.observability.logging_setup import get_logger

log = get_logger("cuong_agent.checkpointer")

# 30 days retention for checkpoints
CHECKPOINT_TTL_S = 30 * 24 * 60 * 60


@asynccontextmanager
async def open_checkpointer(settings: Settings | None = None) -> AsyncIterator[Any]:
    """
    Mở checkpointer async và gọi setup() nếu cần.

    Ưu tiên MongoDB khi MONGODB_URI có; không thì sqlite (local dev, logged).
    """
    cfg = settings or Settings()
    mongo_uri = (cfg.mongodb_uri or "").strip()

    if mongo_uri or cfg.checkpoint_backend == "mongodb":
        if not mongo_uri:
            msg = "checkpoint_backend=mongodb nhưng MONGODB_URI trống"
            raise ValueError(msg)
        from langgraph.checkpoint.mongodb import MongoDBSaver
        from pymongo import MongoClient

        client = MongoClient(mongo_uri)
        try:
            saver = MongoDBSaver(
                client,
                db_name=cfg.mongodb_db,
                ttl=CHECKPOINT_TTL_S,
            )
            log.info(
                "checkpointer_mongodb",
                db=cfg.mongodb_db,
                ttl_s=CHECKPOINT_TTL_S,
            )
            yield saver
        finally:
            client.close()
        return

    if cfg.checkpoint_backend == "postgres":
        if not cfg.postgres_uri:
            msg = "checkpoint_backend=postgres nhưng POSTGRES_URI trống"
            raise ValueError(msg)
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        except ImportError as exc:
            msg = "Cần psycopg[binary] để dùng AsyncPostgresSaver"
            raise RuntimeError(msg) from exc
        async with AsyncPostgresSaver.from_conn_string(cfg.postgres_uri) as saver:
            await saver.setup()
            log.info("checkpointer_postgres_async")
            yield saver
        return

    cfg.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    conn_str = str(cfg.sqlite_path)
    async with AsyncSqliteSaver.from_conn_string(conn_str) as saver:
        await saver.setup()
        log.info(
            "checkpointer_sqlite_async_fallback",
            path=conn_str,
            reason="MONGODB_URI unset",
        )
        yield saver


def build_memory_checkpointer() -> Any:
    """Checkpointer in-memory cho test (hỗ trợ async)."""
    from langgraph.checkpoint.memory import MemorySaver

    return MemorySaver()


def build_checkpointer(settings: Settings | None = None) -> Any:
    """
    Deprecated cho serve path: sync SqliteSaver không hỗ trợ ainvoke.

    Trả MemorySaver để không phá import cũ; production dùng open_checkpointer().
    """
    del settings
    log.warning("build_checkpointer_deprecated_use_open_checkpointer")
    return build_memory_checkpointer()
