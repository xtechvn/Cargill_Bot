"""Nhãn tiếng Việt cho bước luồng CMS - không để mã English lọt ra câu trả lời."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cuong_agent.dates import ResolvedDateRange

STAGE_LABELS: dict[str, str] = {
    "registered": "Đã đăng ký",
    "factory": "Đã vào nhà máy",
    "processing": "Đang phân loại",
    "call_scale": "Đã gọi cân",
    "weighed_in": "Đã cân vào",
    "trough": "Đang ở máng",
    "weighed_out": "Đã cân ra",
}

RAW_STAGE_CODES: frozenset[str] = frozenset(STAGE_LABELS)
_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(re.escape(c) for c in sorted(RAW_STAGE_CODES))
    + r")(?![A-Za-z0-9_])"
)


def stage_label(code: str) -> str:
    return STAGE_LABELS.get(code.strip().lower(), code)


def label_leaks_code(text: str) -> bool:
    return bool(_CODE_RE.search(text))


def answer_contains_raw_stage_code(text: str) -> bool:
    """True nếu câu trả lời còn mã bước English (factory, weighed_in, …).

    Bỏ qua URL / markdown / code / HTML (vd. /audio/trough/so_4.mp3).
    """
    from cuong_agent.cms.text_protect import unprotected_search

    return bool(unprotected_search(_CODE_RE, text))


def annotate_stages(obj: Any) -> Any:
    """Gắn flowStageLabel / labels tiếng Việt vào JSON tool."""
    if isinstance(obj, list):
        return [annotate_stages(x) for x in obj]
    if not isinstance(obj, dict):
        return obj
    out: dict[str, Any] = {k: annotate_stages(v) for k, v in obj.items()}
    stage = out.get("flowStage")
    if isinstance(stage, str) and stage.lower() in RAW_STAGE_CODES:
        existing = out.get("flowStageLabel")
        if not isinstance(existing, str) or label_leaks_code(existing):
            out["flowStageLabel"] = stage_label(stage)
    counts = out.get("countsByStage")
    if isinstance(counts, dict):
        out["countsByStageLabels"] = {str(k): stage_label(str(k)) for k in counts}
    keys = set(out)
    if keys & RAW_STAGE_CODES and keys <= (RAW_STAGE_CODES | {"all", "labels"}):
        out["labels"] = {k: stage_label(k) for k in out if k in RAW_STAGE_CODES}
    if "isOccupied" in out:
        occ = out.get("isOccupied")
        if isinstance(occ, bool) or occ in {0, 1, "true", "false", "True", "False"}:
            occupied = occ is True or occ == 1 or str(occ).lower() == "true"
            out["isOccupiedLabel"] = "Đang có xe" if occupied else "Trống"
            out["isOccupiedVi"] = out["isOccupiedLabel"]
    return out


def annotate_tool_content(content: str) -> str:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return content
    return json.dumps(annotate_stages(parsed), ensure_ascii=False)


def annotate_and_enrich_tool_content(
    content: str,
    *,
    time_range: ResolvedDateRange | None = None,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> str:
    """Unwrap MCP blocks first, then stage labels + weights + countSummary."""
    import json as _json

    from cuong_agent.cms.counts import enrich_tool_json_if_vehicle_list
    from cuong_agent.cms.mcp_unwrap import tool_content_to_json_str, unwrap_mcp_text_blocks
    from cuong_agent.cms.weights import enrich_weights_in_obj

    content = tool_content_to_json_str(content)
    parsed = unwrap_mcp_text_blocks(content)
    if isinstance(parsed, str):
        try:
            parsed = _json.loads(parsed)
        except _json.JSONDecodeError:
            return content
    if not isinstance(parsed, (dict, list)):
        return content
    parsed = enrich_weights_in_obj(annotate_stages(parsed))
    # Sanitize avgTimePerCompletedCarHour (CMS SP can return negative hours)
    if isinstance(parsed, dict) and (
        "avgTimePerCompletedCarHour" in parsed
        or "avgTimePerCompletedCar_Hour" in parsed
    ):
        from cuong_agent.cms.stats import enrich_stats_summary

        parsed = enrich_stats_summary(parsed)
    # Also unwrap MCP envelope {success, data:{avgTime...}}
    if isinstance(parsed, dict) and isinstance(parsed.get("data"), dict):
        data = parsed["data"]
        if "avgTimePerCompletedCarHour" in data or "avgTimePerCompletedCar_Hour" in data:
            from cuong_agent.cms.stats import enrich_stats_summary

            parsed = {**parsed, "data": enrich_stats_summary(data)}
    staged = _json.dumps(parsed, ensure_ascii=False)
    return enrich_tool_json_if_vehicle_list(staged, time_range=time_range, tz_name=tz_name)


def stage_prompt_block() -> str:
    lines = ", ".join(f"{code} = {label}" for code, label in STAGE_LABELS.items())
    return (
        "Khi nói về bước luồng, LUÔN dùng nhãn tiếng Việt (flowStageLabel / labels), "
        "không in mã tiếng Anh. Bảng mã: "
        f"{lines}. "
        "Ví dụ đúng: 'đang ở bước Đã vào nhà máy'. Không viết 'factory', 'processing', …"
    )
