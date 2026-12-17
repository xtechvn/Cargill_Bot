"""Câu trả lời người dùng không được lộ tên field API / mã lỗi / HTTP."""

from __future__ import annotations

import re

from cuong_agent.cms.text_protect import unprotected_finditer

# Tên field / tham số CMS không được in ra UI.
FORBIDDEN_ANSWER_PATTERNS: tuple[str, ...] = (
    r"registerDateOnline",
    r"RegisterDateOnline",
    r"TIME_RESET",
    r"fromDate",
    r"toDate",
    r"pageSize",
    r"totalCount",
    r"flowStage(?!Label)",
    r"isOccupied",
    r"NetWeightKg",
    r"ObdTotalKg",
    r"maskedPlates",
    r"phoneLast4",
    r"vehicleNumber",
    r"count_registrations",
    r"headlineVi",
    r"summaryMarkdown",
    r"countSummary",
    r"date=",
    r"scaleAudioUrl",
    r"troughAudioUrl",
    r"troughNumberAudioUrl",
    r"scaleAudioReachable",
    r"troughAudioReachable",
    r"checkReachable",
    r"vehicleInspectionId",
    r"get_vehicle_audio",
    r"Lỗi\s*CMS",
    r"HTTP\s*\d{3}",
    r"\[[A-Z]{2,}(?:_[A-Z0-9]+)+\]",
    r"\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b",
)

_FORBIDDEN_RE = re.compile("|".join(f"(?:{p})" for p in FORBIDDEN_ANSWER_PATTERNS))


def answer_api_jargon_hits(text: str) -> list[str]:
    if not text:
        return []
    # Bỏ qua URL / markdown / code / HTML — tránh false positive trên path /audio/trough/
    return sorted({m.group(0) for m in unprotected_finditer(_FORBIDDEN_RE, text)})


def answer_contains_api_jargon(text: str) -> bool:
    return bool(answer_api_jargon_hits(text))
