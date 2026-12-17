"""Gợi ý API còn thiếu — heuristic từ câu hỏi + nghiệp vụ BD (LLM optional)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ApiSuggestion:
    name: str
    params: dict[str, Any]
    data_needed: str
    proposed_endpoint: str
    source_tables: list[str]


_RULES: list[tuple[tuple[str, ...], ApiSuggestion]] = [
    (
        ("máng", "trough", "board máng", "phòng chờ máng"),
        ApiSuggestion(
            name="get_troughs_board",
            params={},
            data_needed="Xe đang giữ từng máng + trạng thái máng",
            proposed_endpoint="GET /api/chatbot/troughs/board",
            source_tables=["VehicleInspection", "TroughWeight"],
        ),
    ),
    (
        ("đăng kiểm", "inspection", "hết hạn", "sắp hết"),
        ApiSuggestion(
            name="get_inspections_expiring",
            params={"days": 7},
            data_needed="Biển số + hạn đăng kiểm + số ngày còn lại",
            proposed_endpoint="GET /api/chatbot/inspections/expiring?days=",
            source_tables=["Inspection"],
        ),
    ),
    (
        ("obd", "delivery", "kế hoạch giao"),
        ApiSuggestion(
            name="get_obd_daily",
            params={"date": "YYYY-MM-DD"},
            data_needed="OBD theo ngày LoadingDate / Version",
            proposed_endpoint="GET /api/chatbot/obd/daily?date=",
            source_tables=["ObdConfig", "VehicleInspectionObd"],
        ),
    ),
    (
        ("chênh lệch", "duyệt cân", "pm reviewed", "ngoại lệ cân"),
        ApiSuggestion(
            name="get_weighing_exceptions",
            params={"date": "YYYY-MM-DD"},
            data_needed="Xe có weighApproval ≠ OK trong ngày",
            proposed_endpoint="GET /api/chatbot/weighing/exceptions?date=",
            source_tables=["VehicleInspection", "VehicleMultiWeight"],
        ),
    ),
    (
        ("hàng đợi", "stt", "vị trí", "tt đăng tài"),
        ApiSuggestion(
            name="get_queue_position",
            params={"plate": "...", "phoneLast4": "****"},
            data_needed="LoadingOrder / vị trí tương đối của đúng xe tài xế",
            proposed_endpoint="GET /api/chatbot/driver/queue-position",
            source_tables=["VehicleInspection"],
        ),
    ),
    (
        ("gọi cân", "gọi máng", "loa", "đã gọi"),
        ApiSuggestion(
            name="get_call_status",
            params={"plate": "...", "phoneLast4": "****"},
            data_needed="Trạng thái gọi cân/máng của đúng xe",
            proposed_endpoint="GET /api/chatbot/driver/call-status",
            source_tables=["VehicleInspection"],
        ),
    ),
    (
        ("thống kê", "báo cáo", "summary", "năng suất"),
        ApiSuggestion(
            name="get_stats_summary",
            params={"date": "YYYY-MM-DD"},
            data_needed="Tổng hợp SP_CountTotalVehicleInspectionSynthetic",
            proposed_endpoint="GET /api/chatbot/stats/summary",
            source_tables=["VehicleInspection", "TroughWeight"],
        ),
    ),
]


def suggest_missing_api(question_masked: str) -> ApiSuggestion:
    """Heuristic deterministic; LLM chỉ dùng khi caller muốn làm giàu thêm."""
    q = question_masked.lower()
    for needles, suggestion in _RULES:
        if any(n in q for n in needles):
            return suggestion
    return ApiSuggestion(
        name="unknown_capability",
        params={"question": question_masked[:200]},
        data_needed="Cần xác định bảng/API CMS phù hợp với câu hỏi ngoài phạm vi tool hiện có",
        proposed_endpoint="GET /api/chatbot/<proposed>",
        source_tables=["VehicleInspection"],
    )
