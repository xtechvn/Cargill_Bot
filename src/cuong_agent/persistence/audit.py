"""Audit log JSONL — mọi tool call có thể replay."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


class AuditEvent(BaseModel):
    event_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    thread_id: str
    actor: str  # user id / "system" / "agent"
    tool_name: str
    arguments: dict[str, Any]
    decision: Literal[
        "auto_read",
        "auto_approve_session",
        "pending",
        "approved",
        "edited",
        "rejected",
        "executed",
        "error",
    ]
    result: Any | None = None
    error: str | None = None
    request_id: str | None = None
    latency_ms: float | None = None  # thời gian tool; không ghi PII

    def to_replay_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class AuditLogger:
    """Ghi append-only JSONL; hỗ trợ đọc lại theo thread."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: AuditEvent) -> None:
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event.to_replay_dict(), ensure_ascii=False) + "\n")

    def replay(self, thread_id: str | None = None) -> list[AuditEvent]:
        if not self._path.exists():
            return []
        events: list[AuditEvent] = []
        with self._path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                event = AuditEvent.model_validate(json.loads(line))
                if thread_id is None or event.thread_id == thread_id:
                    events.append(event)
        return events
