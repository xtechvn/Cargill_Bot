"""Thống kê ngày — sanitize avgTime; không bao giờ trả số giờ âm."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from cuong_agent.dates import DEFAULT_TZ

AVG_HOURS_INSUFFICIENT_VI = "chưa đủ dữ liệu"


def _parse_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=None)
    s = str(raw).strip()
    if not s:
        return None
    # CMS thường trả naive local VN
    try:
        if s.endswith("Z"):
            return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def trip_completion_hours(trip: dict[str, Any]) -> float | None:
    """
    Giờ hoàn tất 1 chuyến = end - start (giờ).

    start: RegisterDateOnline (ưu tiên) / VehicleWeighingTimeComeIn
    end: VehicleWeighingTimeComplete / VehicleWeighingTimeComeOut

    Chỉ tính khi cả hai hợp lệ và end >= start.
    """
    start = _parse_dt(
        trip.get("registerDateOnline")
        or trip.get("RegisterDateOnline")
        or trip.get("vehicleWeighingTimeComeIn")
        or trip.get("VehicleWeighingTimeComeIn")
    )
    end = _parse_dt(
        trip.get("vehicleWeighingTimeComplete")
        or trip.get("VehicleWeighingTimeComplete")
        or trip.get("vehicleWeighingTimeComeOut")
        or trip.get("VehicleWeighingTimeComeOut")
    )
    if start is None or end is None:
        return None
    # So sánh naive cùng hệ (CMS local); bỏ trip lệch múi nếu end < start
    delta = (end - start).total_seconds() / 3600.0
    if delta < 0:
        return None
    return delta


def average_completion_hours(trips: list[dict[str, Any]]) -> float | None:
    """Trung bình giờ hoàn tất — chỉ trip có start/end hợp lệ, end>=start. Không bao giờ âm."""
    vals: list[float] = []
    for trip in trips:
        h = trip_completion_hours(trip)
        if h is not None:
            vals.append(h)
    if not vals:
        return None
    avg = sum(vals) / len(vals)
    assert avg >= 0.0
    return avg


def sanitize_avg_time_hours(cms_value: Any) -> float | None:
    """
    CMS SP AvgTimePerCompletedCar_Hour có thể âm (đảo start/end hoặc lệch TZ).

    Root cause: SP/aggregates lấy TotalTime / completed cars mà không loại chuyến
    end < start (thường do VehicleWeighingTime* vs RegisterDateOnline lệch ngày/TZ
    hoặc field order sai). Chatbot không tin số âm — trả None (= chưa đủ dữ liệu).
    """
    if cms_value is None:
        return None
    try:
        v = float(cms_value)
    except (TypeError, ValueError):
        return None
    if v != v or v < 0:  # NaN or negative
        return None
    return v


def format_avg_hours_vi(hours: float | None) -> str:
    if hours is None:
        return AVG_HOURS_INSUFFICIENT_VI
    # Làm tròn 2 chữ số; không bao giờ âm
    assert hours >= 0
    return f"{hours:.2f} giờ"


def enrich_stats_summary(payload: dict[str, Any], *, trips: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Chuẩn hoá stats summary trước khi đưa cho LLM/UI."""
    out = dict(payload)
    recomputed: float | None = None
    if trips:
        recomputed = average_completion_hours(trips)
    cms_raw = out.get("avgTimePerCompletedCarHour")
    sanitized = sanitize_avg_time_hours(cms_raw)
    final = recomputed if recomputed is not None else sanitized
    out["avgTimePerCompletedCarHour"] = final
    out["avgTimePerCompletedCarHourLabelVi"] = format_avg_hours_vi(final)
    out["_avgTimeSanitized"] = True
    # Gợi ý TZ nghiệp vụ (không PII)
    out.setdefault("_timezone", DEFAULT_TZ)
    return out
