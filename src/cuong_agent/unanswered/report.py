"""Báo cáo tuần câu hỏi chưa trả lời — markdown tiếng Việt."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cuong_agent.unanswered.mask import normalize_for_cluster
from cuong_agent.unanswered.store import UnansweredQuestion
from cuong_agent.unanswered.suggest import suggest_missing_api


@dataclass
class QuestionCluster:
    key: str
    count: int
    examples: list[str]
    reasons: Counter[str]
    suggested_name: str
    suggested_endpoint: str
    suggested_params: dict[str, Any]
    source_tables: list[str]
    data_needed: str


def cluster_questions(rows: list[UnansweredQuestion]) -> list[QuestionCluster]:
    buckets: dict[str, list[UnansweredQuestion]] = defaultdict(list)
    for row in rows:
        key = normalize_for_cluster(row.question_masked) or "(trống)"
        buckets[key].append(row)

    clusters: list[QuestionCluster] = []
    for key, items in buckets.items():
        reasons: Counter[str] = Counter(i.reason for i in items)
        # ưu tiên suggestion đã lưu; fallback heuristic
        named = next((i for i in items if i.suggested_api_name), None)
        if named and named.suggested_api_name:
            sug = suggest_missing_api(named.question_masked)
            name = named.suggested_api_name
            params = named.suggested_api_params or sug.params
            data_needed = named.suggested_data_needed or sug.data_needed
            endpoint = sug.proposed_endpoint
            tables = sug.source_tables
        else:
            sug = suggest_missing_api(items[0].question_masked)
            name = sug.name
            params = sug.params
            data_needed = sug.data_needed
            endpoint = sug.proposed_endpoint
            tables = sug.source_tables
        examples = []
        for i in items[:3]:
            if i.question_masked not in examples:
                examples.append(i.question_masked)
        clusters.append(
            QuestionCluster(
                key=key,
                count=len(items),
                examples=examples,
                reasons=reasons,
                suggested_name=name,
                suggested_endpoint=endpoint,
                suggested_params=params,
                source_tables=tables,
                data_needed=data_needed,
            )
        )
    clusters.sort(key=lambda c: (-c.count, c.key))
    return clusters


def render_markdown_report(
    rows: list[UnansweredQuestion],
    *,
    from_iso: str,
    to_iso: str,
) -> str:
    clusters = cluster_questions(rows)
    by_mode = Counter(r.mode for r in rows)
    by_reason = Counter(r.reason for r in rows)
    lines: list[str] = [
        "# Báo cáo câu hỏi chưa trả lời",
        "",
        f"- **Khoảng thời gian:** `{from_iso}` → `{to_iso}`",
        f"- **Tổng số:** {len(rows)}",
        f"- **Theo mode:** {dict(by_mode)}",
        f"- **Theo lý do:** {dict(by_reason)}",
        f"- **Số cụm:** {len(clusters)}",
        "",
        "## Các cụm câu hỏi tương tự",
        "",
    ]
    if not clusters:
        lines.append("_Không có bản ghi trong khoảng này._")
        lines.append("")
        return "\n".join(lines)

    for idx, c in enumerate(clusters, start=1):
        lines.append(f"### {idx}. `{c.key}` ({c.count})")
        lines.append("")
        lines.append(f"- Lý do: {dict(c.reasons)}")
        lines.append("- Ví dụ (đã mask):")
        for ex in c.examples:
            lines.append(f"  - {ex}")
        lines.append(f"- API đề xuất: `{c.suggested_name}`")
        lines.append(f"- Endpoint: `{c.suggested_endpoint}`")
        lines.append(f"- Params: `{c.suggested_params}`")
        lines.append(f"- Bảng nguồn: {', '.join(c.source_tables)}")
        lines.append(f"- Dữ liệu cần: {c.data_needed}")
        lines.append("")
    lines.append(f"_Sinh lúc {datetime.now().isoformat(timespec='seconds')}_")
    lines.append("")
    return "\n".join(lines)
