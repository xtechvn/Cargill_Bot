"""Single-use SSO nonces (Mongo TTL or memory)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


class MemoryNonceStore:
    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    async def try_consume(self, nonce: str, *, expires_at_unix: int) -> bool:
        # Không purge theo wall-clock: golden/SSO tests inject "now" trong quá khứ
        # so với expires_at; Mongo TTL lo production. Ở đây chỉ single-use.
        del expires_at_unix  # stored for API parity; memory keeps until process end
        if nonce in self._seen:
            return False
        self._seen[nonce] = 1
        return True


class MongoNonceStore:
    def __init__(self, db: Any) -> None:
        self._col = db["sso_nonces"]

    async def ensure_indexes(self) -> None:
        # Chỉ TTL — _id đã unique sẵn; mongod 8 từ chối unique=True trên _id.
        await self._col.create_index([("expires_at", 1)], expireAfterSeconds=0)

    async def try_consume(self, nonce: str, *, expires_at_unix: int) -> bool:
        expires_at = datetime.fromtimestamp(int(expires_at_unix), tz=UTC)
        try:
            await self._col.insert_one({"_id": nonce, "expires_at": expires_at})
            return True
        except Exception:
            # duplicate key → reused
            return False
