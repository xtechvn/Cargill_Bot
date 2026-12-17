"""SQLite + JSONL mirror cho unanswered_questions."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass
class UnansweredQuestion:
    id: str
    timestamp: str
    mode: str
    thread_id: str
    question_masked: str
    reason: str
    tools_tried: list[str]
    suggested_api_name: str | None = None
    suggested_api_params: dict[str, Any] | None = None
    suggested_data_needed: str | None = None

    def to_row(self) -> dict[str, Any]:
        d = asdict(self)
        d["tools_tried"] = json.dumps(self.tools_tried, ensure_ascii=False)
        d["suggested_api_params"] = json.dumps(self.suggested_api_params or {}, ensure_ascii=False)
        return d


class UnansweredStore:
    def __init__(self, db_path: Path, jsonl_path: Path | None = None) -> None:
        self._db_path = db_path
        self._jsonl_path = jsonl_path or db_path.with_suffix(".jsonl")
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS unanswered_questions (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    question_masked TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    tools_tried TEXT NOT NULL,
                    suggested_api_name TEXT,
                    suggested_api_params TEXT,
                    suggested_data_needed TEXT
                )
                """
            )
            conn.commit()

    def add(
        self,
        *,
        mode: str,
        thread_id: str,
        question_masked: str,
        reason: str,
        tools_tried: list[str],
        suggested_api_name: str | None = None,
        suggested_api_params: dict[str, Any] | None = None,
        suggested_data_needed: str | None = None,
    ) -> UnansweredQuestion:
        row = UnansweredQuestion(
            id=str(uuid4()),
            timestamp=datetime.now(UTC).isoformat(),
            mode=mode,
            thread_id=thread_id,
            question_masked=question_masked,
            reason=reason,
            tools_tried=tools_tried,
            suggested_api_name=suggested_api_name,
            suggested_api_params=suggested_api_params,
            suggested_data_needed=suggested_data_needed,
        )
        data = row.to_row()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO unanswered_questions
                (id, timestamp, mode, thread_id, question_masked, reason, tools_tried,
                 suggested_api_name, suggested_api_params, suggested_data_needed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["id"],
                    data["timestamp"],
                    data["mode"],
                    data["thread_id"],
                    data["question_masked"],
                    data["reason"],
                    data["tools_tried"],
                    data["suggested_api_name"],
                    data["suggested_api_params"],
                    data["suggested_data_needed"],
                ),
            )
            conn.commit()
        with self._jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")
        return row

    def list_between(self, from_iso: str, to_iso: str) -> list[UnansweredQuestion]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM unanswered_questions
                WHERE timestamp >= ? AND timestamp <= ?
                ORDER BY timestamp ASC
                """,
                (from_iso, to_iso),
            ).fetchall()
        out: list[UnansweredQuestion] = []
        for r in rows:
            out.append(
                UnansweredQuestion(
                    id=r["id"],
                    timestamp=r["timestamp"],
                    mode=r["mode"],
                    thread_id=r["thread_id"],
                    question_masked=r["question_masked"],
                    reason=r["reason"],
                    tools_tried=json.loads(r["tools_tried"] or "[]"),
                    suggested_api_name=r["suggested_api_name"],
                    suggested_api_params=json.loads(r["suggested_api_params"] or "{}") or None,
                    suggested_data_needed=r["suggested_data_needed"],
                )
            )
        return out
