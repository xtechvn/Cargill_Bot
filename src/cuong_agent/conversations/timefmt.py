"""Timezone-aware ISO-8601 with Z for API JSON (tránh lệch 7h trên browser)."""

from __future__ import annotations

from datetime import UTC, datetime


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso_z(dt: datetime) -> str:
    """Serialize as ``2026-12-15T15:53:16.123Z`` (UTC, always Z)."""
    u = ensure_utc(dt)
    # Milliseconds precision, Z suffix (RFC 3339)
    return u.strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(u.microsecond / 1000):03d}Z"
