"""Đếm lượt/xe + bảng markdown - deterministic, không nhờ LLM đếm."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from cuong_agent.cms.stages import STAGE_LABELS, stage_label
from cuong_agent.dates import DEFAULT_TZ, ResolvedDateRange, format_clock


@dataclass(frozen=True)
class VehicleCountSummary:
    trip_count: int
    unique_plates: int
    duplicate_plates: tuple[str, ...]
    filtered_trip_count: int | None = None
    items_shown: int = 0
    total_count_api: int | None = None
    truncated: bool = False
    time_filter_applied: bool = False
    missing_timestamps: int = 0
    date_iso: str | None = None

    def headline_vi(self) -> str:
        base = f"{self.trip_count} lượt đăng ký, {self.unique_plates} xe khác nhau"
        if self.duplicate_plates:
            base += f" (trùng biển: {', '.join(self.duplicate_plates)})"
        if self.time_filter_applied and self.filtered_trip_count is not None:
            date_part = ""
            if self.date_iso:
                try:
                    y, m, d = (int(x) for x in self.date_iso.split("-"))
                    date_part = f" ngày {d:02d}/{m:02d}/{y}"
                except ValueError:
                    date_part = f" ngày {self.date_iso}"
            base = (
                f"Trong khung giờ{date_part}: {self.filtered_trip_count} lượt "
                f"(toàn ngày: {self.trip_count} lượt / {self.unique_plates} xe)"
            )
            if self.missing_timestamps:
                base += f"; {self.missing_timestamps} dòng thiếu giờ đăng ký"
        if self.truncated:
            base += ". Cảnh báo: danh sách chưa đủ dòng, cần xem thêm."
        return base


@dataclass(frozen=True)
class RegistrationRow:
    plate: str
    time: str | None
    stage_vi: str
    register_dt: datetime | None = None


@dataclass(frozen=True)
class RegistrationCountResult:
    """Typed summary cho tool count_registrations."""

    date: str
    trips: int
    unique_plates: int
    missing_time: int
    rows: tuple[RegistrationRow, ...]
    duplicate_plates: tuple[str, ...] = ()
    filtered_trips: int | None = None
    from_time: str | None = None
    to_time: str | None = None
    date_basis: str = "calendar"
    time_reset: str = "17:55"
    truncated: bool = False
    total_fetched: int = 0

    @property
    def date_basis_vi(self) -> str:
        try:
            y, m, d = (int(x) for x in self.date.split("-"))
            date_vi = f"{d:02d}/{m:02d}/{y}"
        except ValueError:
            date_vi = self.date
        t0 = "00:00"
        t1 = "23:59"
        if self.filtered_trips is not None and (self.from_time or self.to_time):
            t0 = self.from_time or "00:00"
            t1 = self.to_time or "23:59"
        return f"Tính theo giờ đăng ký từ {t0} đến {t1} ngày {date_vi}"

    def headline_vi(self) -> str:
        if self.filtered_trips is not None and (self.from_time or self.to_time):
            try:
                y, m, d = (int(x) for x in self.date.split("-"))
                date_vi = f"{d:02d}/{m:02d}/{y}"
            except ValueError:
                date_vi = self.date
            t0 = self.from_time or "?"
            t1 = self.to_time or "?"
            base = (
                f"Trong khung giờ {t0}-{t1} ngày {date_vi}: {self.filtered_trips} lượt "
                f"(toàn ngày: {self.trips} lượt / {self.unique_plates} xe khác nhau)"
            )
        else:
            base = f"{self.trips} lượt đăng ký, {self.unique_plates} xe khác nhau"
        if self.duplicate_plates:
            base += f" (trùng biển: {', '.join(self.duplicate_plates)})"
        if self.missing_time:
            base += f"; {self.missing_time} dòng thiếu giờ đăng ký"
        if self.truncated:
            base += f". Cảnh báo: chỉ lấy được {self.total_fetched} dòng từ CMS."
        return base

    def summary_markdown(self) -> str:
        lines = [f"**{self.headline_vi()}**", ""]
        if self.rows:
            lines.extend(
                [
                    "| Biển số | Giờ đăng ký | Bước |",
                    "| --- | --- | --- |",
                ]
            )
            for r in self.rows:
                lines.append(f"| {r.plate} | {r.time or '-'} | {r.stage_vi} |")
            lines.append("")
        lines.append(f"_{self.date_basis_vi}_")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "trips": self.trips,
            "unique_plates": self.unique_plates,
            "missing_time": self.missing_time,
            "filtered_trips": self.filtered_trips,
            "from_time": self.from_time,
            "to_time": self.to_time,
            "date_basis": self.date_basis,
            "date_basis_vi": self.date_basis_vi,
            "time_reset": self.time_reset,
            "truncated": self.truncated,
            "duplicate_plates": list(self.duplicate_plates),
            "headlineVi": self.headline_vi(),
            "summaryMarkdown": self.summary_markdown(),
            "rows": [{"plate": r.plate, "time": r.time, "stage_vi": r.stage_vi} for r in self.rows],
            "_instruction": (
                "Dùng headlineVi/summaryMarkdown/rows đúng như tool trả. "
                "KHÔNG tự đếm lại. Cùng biển nhiều dòng = nhiều lượt."
            ),
        }


def _norm_plate(raw: str | None) -> str:
    if not raw:
        return ""
    return "".join(c for c in raw.upper() if c.isalnum())


def _parse_ts(raw: Any, tz: ZoneInfo) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=tz)
        return raw.astimezone(tz)
    if isinstance(raw, (int, float)):
        return None
    s = str(raw).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def _parse_hhmm(raw: str | None) -> time | None:
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip().lower().replace("h", ":")
    parts = s.split(":")
    try:
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 and parts[1] else 0
    except ValueError:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return time(h, m)


def extract_items(payload: Any) -> tuple[list[dict[str, Any]], int | None]:
    from cuong_agent.cms.mcp_unwrap import unwrap_mcp_text_blocks

    payload = unwrap_mcp_text_blocks(payload)
    if (
        isinstance(payload, dict)
        and "data" in payload
        and ("success" in payload or "code" in payload)
    ):
        payload = unwrap_mcp_text_blocks(payload.get("data"))
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)], len(payload)
    if not isinstance(payload, dict):
        return [], None
    items = payload.get("items")
    if isinstance(items, list):
        vehicles = [x for x in items if isinstance(x, dict) and x.get("type") != "text"]
        total = payload.get("totalCount")
        total_i = int(total) if isinstance(total, (int, float)) else len(vehicles)
        return vehicles, total_i
    return [], None


def filter_items_calendar_day(
    items: list[dict[str, Any]],
    day: date,
    *,
    tz_name: str = DEFAULT_TZ,
) -> tuple[list[dict[str, Any]], int]:
    """Giữ dòng có registerDateOnline thuộc ngày lịch `day`. Trả (rows, missing_time)."""
    tz = ZoneInfo(tz_name)
    kept: list[dict[str, Any]] = []
    missing = 0
    for it in items:
        ts = _parse_ts(
            it.get("registerDateOnline")
            or it.get("RegisterDateOnline")
            or it.get("registrationTime"),
            tz,
        )
        if ts is None:
            missing += 1
            continue
        if ts.date() == day:
            kept.append(it)
    return kept, missing


def summarize_vehicle_items(
    items: list[dict[str, Any]],
    *,
    total_count: int | None = None,
    time_range: ResolvedDateRange | None = None,
    tz_name: str = DEFAULT_TZ,
) -> tuple[VehicleCountSummary, list[dict[str, Any]], str]:
    tz = ZoneInfo(tz_name)
    working = list(items)
    missing_ts = 0
    time_applied = False
    if time_range and time_range.has_time_filter:
        time_applied = True
        filtered: list[dict[str, Any]] = []
        for it in working:
            ts = _parse_ts(
                it.get("registerDateOnline")
                or it.get("RegisterDateOnline")
                or it.get("registrationTime"),
                tz,
            )
            if ts is None:
                missing_ts += 1
                continue
            if time_range.start <= ts < time_range.end:
                filtered.append(it)
        working = filtered

    plates = [
        _norm_plate(str(it.get("vehicleNumber") or it.get("VehicleNumber") or "")) for it in working
    ]
    plates = [p for p in plates if p]
    unique = sorted(set(plates))
    dupes = sorted({p for p in plates if plates.count(p) > 1})
    if time_applied:
        all_plates = [
            _norm_plate(str(it.get("vehicleNumber") or it.get("VehicleNumber") or ""))
            for it in items
        ]
        all_plates = [p for p in all_plates if p]
        date_iso = time_range.start.date().isoformat() if time_range else None
        summary = VehicleCountSummary(
            trip_count=len(items),
            unique_plates=len(set(all_plates)),
            duplicate_plates=tuple(sorted({p for p in all_plates if all_plates.count(p) > 1})),
            filtered_trip_count=len(working),
            items_shown=len(working),
            total_count_api=total_count,
            truncated=bool(total_count and total_count > len(items)),
            time_filter_applied=True,
            missing_timestamps=missing_ts,
            date_iso=date_iso,
        )
    else:
        date_iso = time_range.start.date().isoformat() if time_range else None
        summary = VehicleCountSummary(
            trip_count=len(working),
            unique_plates=len(unique),
            duplicate_plates=tuple(dupes),
            filtered_trip_count=None,
            items_shown=len(working),
            total_count_api=total_count,
            truncated=bool(total_count and total_count > len(items)),
            time_filter_applied=False,
            missing_timestamps=0,
            date_iso=date_iso,
        )

    rows: list[str] = [
        "| Biển số | Giờ đăng ký | Bước |",
        "| --- | --- | --- |",
    ]
    for it in working:
        plate = str(it.get("vehicleNumber") or it.get("VehicleNumber") or "-")
        ts = _parse_ts(
            it.get("registerDateOnline")
            or it.get("RegisterDateOnline")
            or it.get("registrationTime"),
            tz,
        )
        ts_s = f"{format_clock(ts)} {ts.strftime('%d/%m')}" if ts else "-"
        stage = it.get("flowStageLabel") or stage_label(str(it.get("flowStage") or ""))
        if isinstance(stage, str) and stage in STAGE_LABELS:
            stage = STAGE_LABELS[stage]
        rows.append(f"| {plate} | {ts_s} | {stage} |")

    table = "\n".join(rows) if working else "_Không có dòng nào trong phạm vi._"
    md = f"**{summary.headline_vi()}**\n\n{table}"
    if time_applied and missing_ts:
        md += f"\n\n_Lưu ý: {missing_ts} dòng thiếu giờ đăng ký nên không lọc theo giờ được._"
    return summary, working, md


def build_registration_count(
    items: list[dict[str, Any]],
    *,
    day: date,
    from_time: str | None = None,
    to_time: str | None = None,
    tz_name: str = DEFAULT_TZ,
    time_reset: str = "17:55",
    truncated: bool = False,
    total_fetched: int | None = None,
) -> RegistrationCountResult:
    """Đếm theo ngày lịch registerDateOnline (+ optional khung giờ)."""
    tz = ZoneInfo(tz_name)
    day_items, missing_on_day_fetch = filter_items_calendar_day(items, day, tz_name=tz_name)
    # missing_time = rows that matched day window fetch but lack timestamp aren't in day_items;
    # also count items whose date matches after parse failures among candidates for the day
    missing_time = 0
    for it in items:
        ts = _parse_ts(
            it.get("registerDateOnline")
            or it.get("RegisterDateOnline")
            or it.get("registrationTime"),
            tz,
        )
        if ts is None:
            missing_time += 1

    t0 = _parse_hhmm(from_time)
    t1 = _parse_hhmm(to_time)
    display = list(day_items)
    filtered_trips: int | None = None
    if t0 is not None or t1 is not None:
        start = datetime.combine(day, t0 or time(0, 0), tzinfo=tz)
        end = datetime.combine(day, t1 or time(23, 59), tzinfo=tz)
        if t1 is not None:
            # exclusive end at to_time
            end = datetime.combine(day, t1, tzinfo=tz)
        else:
            end = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=tz)
        kept: list[dict[str, Any]] = []
        miss_in_filter = 0
        for it in day_items:
            ts = _parse_ts(
                it.get("registerDateOnline")
                or it.get("RegisterDateOnline")
                or it.get("registrationTime"),
                tz,
            )
            if ts is None:
                miss_in_filter += 1
                continue
            if t1 is not None:
                if start <= ts < end:
                    kept.append(it)
            else:
                if ts >= start:
                    kept.append(it)
        display = kept
        filtered_trips = len(kept)
        missing_time = max(missing_time, miss_in_filter)

    plates_all = [
        _norm_plate(str(it.get("vehicleNumber") or it.get("VehicleNumber") or ""))
        for it in day_items
    ]
    plates_all = [p for p in plates_all if p]
    dupes = tuple(sorted({p for p in plates_all if plates_all.count(p) > 1}))

    reg_rows: list[RegistrationRow] = []
    for it in display:
        plate = str(it.get("vehicleNumber") or it.get("VehicleNumber") or "-")
        ts = _parse_ts(
            it.get("registerDateOnline")
            or it.get("RegisterDateOnline")
            or it.get("registrationTime"),
            tz,
        )
        stage = it.get("flowStageLabel") or stage_label(str(it.get("flowStage") or ""))
        if isinstance(stage, str) and stage in STAGE_LABELS:
            stage = STAGE_LABELS[stage]
        reg_rows.append(
            RegistrationRow(
                plate=plate,
                time=format_clock(ts) if ts else None,
                stage_vi=str(stage or "-"),
                register_dt=ts,
            )
        )
    reg_rows.sort(key=lambda r: (r.time or "99:99", r.plate))

    del missing_on_day_fetch  # reserved for future diagnostics
    return RegistrationCountResult(
        date=day.isoformat(),
        trips=len(day_items),
        unique_plates=len(set(plates_all)),
        missing_time=missing_time,
        rows=tuple(reg_rows),
        duplicate_plates=dupes,
        filtered_trips=filtered_trips,
        from_time=from_time,
        to_time=to_time,
        date_basis="calendar",
        time_reset=time_reset,
        truncated=truncated,
        total_fetched=total_fetched if total_fetched is not None else len(items),
    )


def enrich_vehicle_list_payload(
    payload: Any,
    *,
    time_range: ResolvedDateRange | None = None,
    tz_name: str = DEFAULT_TZ,
) -> Any:
    """Gắn countSummary + summaryMarkdown vào JSON list vehicles."""
    items, total = extract_items(payload)
    if not items and not isinstance(payload, dict):
        return payload
    summary, shown, md = summarize_vehicle_items(
        items, total_count=total, time_range=time_range, tz_name=tz_name
    )
    base: dict[str, Any] = (
        dict(payload) if isinstance(payload, dict) else {"items": items, "totalCount": total}
    )
    # unwrap was already in extract; keep top-level shape of original if envelope
    if isinstance(payload, dict) and "data" in payload and "success" in payload:
        inner = enrich_vehicle_list_payload(
            payload.get("data"), time_range=time_range, tz_name=tz_name
        )
        out = dict(payload)
        out["data"] = inner
        return out
    base["countSummary"] = {
        "tripCount": summary.trip_count,
        "uniquePlates": summary.unique_plates,
        "duplicatePlates": list(summary.duplicate_plates),
        "filteredTripCount": summary.filtered_trip_count,
        "truncated": summary.truncated,
        "timeFilterApplied": summary.time_filter_applied,
        "missingTimestamps": summary.missing_timestamps,
        "headlineVi": summary.headline_vi(),
        "dateIso": summary.date_iso,
    }
    if summary.date_iso:
        base["date"] = summary.date_iso
    base["summaryMarkdown"] = md
    base["itemsForDisplay"] = shown
    base["_instruction"] = (
        "Dùng countSummary.headlineVi và summaryMarkdown để trả lời. "
        "KHÔNG tự đếm lại. Cùng biển số nhiều dòng = nhiều lượt (hợp lệ)."
    )
    return base


def enrich_tool_json_if_vehicle_list(
    content: str,
    *,
    time_range: ResolvedDateRange | None = None,
    tz_name: str = DEFAULT_TZ,
) -> str:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return content
    items, _ = extract_items(parsed)
    if not items:
        return content
    sample = items[0]
    if sample.get("type") == "text":
        return content
    if not any(k in sample for k in ("vehicleNumber", "VehicleNumber", "flowStage", "id")):
        return content
    enriched = enrich_vehicle_list_payload(parsed, time_range=time_range, tz_name=tz_name)
    return json.dumps(enriched, ensure_ascii=False)
