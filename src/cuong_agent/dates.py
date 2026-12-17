"""Ngày giờ nghiệp vụ Asia/Ho_Chi_Minh + resolve cụm tương đối tiếng Việt."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DEFAULT_TZ = "Asia/Ho_Chi_Minh"

_WEEKDAYS_VI = (
    "Thứ Hai",
    "Thứ Ba",
    "Thứ Tư",
    "Thứ Năm",
    "Thứ Sáu",
    "Thứ Bảy",
    "Chủ Nhật",
)


def zoneinfo(name: str | None = None) -> ZoneInfo:
    return ZoneInfo(name or DEFAULT_TZ)


def now_local(tz_name: str | None = None, *, now: datetime | None = None) -> datetime:
    tz = zoneinfo(tz_name)
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def weekday_vi(d: date) -> str:
    # Monday=0 … Sunday=6
    return _WEEKDAYS_VI[d.weekday()]


def format_date_vi(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def format_clock(dt: datetime, *, seconds: bool | None = None) -> str:
    """HH:mm, hoặc HH:mm:ss khi có giây. Không bao giờ kèm phần thập phân."""
    use_s = (dt.second != 0 or dt.microsecond != 0) if seconds is None else seconds
    if use_s:
        return dt.strftime("%H:%M:%S")
    return dt.strftime("%H:%M")


_FRAC_CLOCK = re.compile(r"(\d{1,2}:\d{2}:\d{2})\.\d+")


def strip_fractional_clock(text: str) -> str:
    """21:22:50.77 → 21:22:50 (câu trả lời người dùng)."""
    if not text:
        return text
    return _FRAC_CLOCK.sub(r"\1", text)


def count_period_label(user_text: str, date_iso: str) -> str:
    """Nhãn ngày cho câu đếm: 'Hôm qua (13/12/2026)' / 'Hôm nay (…)'' / 'Ngày …'."""
    try:
        y, m, d = (int(x) for x in str(date_iso).split("-"))
        date_vi = f"{d:02d}/{m:02d}/{y}"
    except ValueError:
        date_vi = str(date_iso)
    low = (user_text or "").lower()
    if "hôm qua" in low or "hom qua" in low:
        return f"Hôm qua ({date_vi})"
    if "hôm nay" in low or "hom nay" in low:
        return f"Hôm nay ({date_vi})"
    return f"Ngày {date_vi}"


def clock_context_block(tz_name: str | None = None, *, now: datetime | None = None) -> str:
    local = now_local(tz_name, now=now)
    d = local.date()
    return (
        f"Bây giờ (timezone {tz_name or DEFAULT_TZ}): "
        f"{format_date_vi(d)} {local.strftime('%H:%M:%S')} - {weekday_vi(d)}. "
        f"Hôm nay = {format_date_vi(d)}; hôm qua = {format_date_vi(d - timedelta(days=1))}. "
        "Đếm đăng ký: gọi count_registrations với date=YYYY-MM-DD (ngày lịch). "
        "CMS GET /vehicles?date=X là cửa sổ đến TIME_RESET (~17:55), không phải cả ngày lịch - "
        "tool count_registrations đã xử lý. Không tự suy ngày từ trí nhớ."
    )


@dataclass(frozen=True)
class ResolvedDateRange:
    """Khoảng thời gian đã resolve (local tz)."""

    label: str
    start: datetime
    end: datetime  # exclusive
    date_param: date  # ngày chính để truyền CMS `date`
    from_date: date | None = None
    to_date: date | None = None
    has_time_filter: bool = False

    @property
    def date_iso(self) -> str:
        return self.date_param.isoformat()


_TIME_RANGE = re.compile(
    r"(?:từ\s+)?(\d{1,2})\s*h(?:\s*(\d{1,2}))?\s*"
    r"(?:đến|tới|-)\s*(\d{1,2})\s*h(?:\s*(\d{1,2}))?"
    r"(?:\s*(sáng|chiều|tối))?",
    re.IGNORECASE,
)
_DDMM = re.compile(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b")
_ISO = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")


def _apply_ampm(hour: int, ampm: str | None) -> int:
    if not ampm:
        return hour
    a = ampm.lower()
    if a == "sáng":
        return hour
    if a in {"chiều", "tối"} and hour < 12:
        return hour + 12
    return hour


def resolve_relative_dates(
    text: str,
    *,
    tz_name: str | None = None,
    now: datetime | None = None,
) -> ResolvedDateRange | None:
    """Parse 'hôm nay/hôm qua/tuần này/tháng trước/dd/mm' (+ tùy chọn khung giờ)."""
    if not text or not text.strip():
        return None
    local = now_local(tz_name, now=now)
    today = local.date()
    low = text.lower()

    target: date | None = None
    label = ""
    from_d: date | None = None
    to_d: date | None = None

    if "hôm qua" in low or "hom qua" in low:
        target = today - timedelta(days=1)
        label = "hôm qua"
    elif "hôm nay" in low or "hom nay" in low:
        target = today
        label = "hôm nay"
    elif "tuần này" in low or "tuan nay" in low:
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=6)
        from_d, to_d, target = start, end, today
        label = "tuần này"
    elif "tháng trước" in low or "thang truoc" in low:
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        from_d, to_d, target = first_prev, last_prev, last_prev
        label = "tháng trước"
    elif "tháng này" in low or "thang nay" in low:
        first = today.replace(day=1)
        last_day = calendar.monthrange(today.year, today.month)[1]
        last = today.replace(day=last_day)
        from_d, to_d, target = first, last, today
        label = "tháng này"
    else:
        m_iso = _ISO.search(text)
        if m_iso:
            target = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            label = format_date_vi(target)
        else:
            m = _DDMM.search(text)
            if m:
                day_i, month_i = int(m.group(1)), int(m.group(2))
                year_s = m.group(3)
                year_i = int(year_s) if year_s else today.year
                if year_i < 100:
                    year_i += 2000
                try:
                    target = date(year_i, month_i, day_i)
                    label = format_date_vi(target)
                except ValueError:
                    return None

    if target is None:
        return None

    start_t = time(0, 0)
    end_exclusive = datetime.combine(target + timedelta(days=1), time(0, 0), tzinfo=local.tzinfo)
    has_time = False

    tm = _TIME_RANGE.search(low)
    if tm and from_d is None:
        h1 = _apply_ampm(int(tm.group(1)), tm.group(5))
        m1 = int(tm.group(2) or 0)
        h2 = _apply_ampm(int(tm.group(3)), tm.group(5))
        m2 = int(tm.group(4) or 0)
        start_t = time(min(h1, 23), min(m1, 59))
        end_t = time(min(h2, 23), min(m2, 59))
        start_dt = datetime.combine(target, start_t, tzinfo=local.tzinfo)
        end_dt = datetime.combine(target, end_t, tzinfo=local.tzinfo)
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)
        end_exclusive = end_dt
        has_time = True
        label = f"{label} {h1:02d}:{m1:02d}-{h2:02d}:{m2:02d}"
    else:
        start_dt = datetime.combine(target, start_t, tzinfo=local.tzinfo)
        if from_d and to_d:
            start_dt = datetime.combine(from_d, time(0, 0), tzinfo=local.tzinfo)
            end_exclusive = datetime.combine(
                to_d + timedelta(days=1), time(0, 0), tzinfo=local.tzinfo
            )

    return ResolvedDateRange(
        label=label,
        start=start_dt,
        end=end_exclusive,
        date_param=target,
        from_date=from_d,
        to_date=to_d,
        has_time_filter=has_time,
    )


def format_resolved_for_prompt(resolved: ResolvedDateRange) -> str:
    call = f"count_registrations(date={resolved.date_iso}"
    if resolved.has_time_filter:
        call += (
            f", from_time={resolved.start.strftime('%H:%M')}, "
            f"to_time={resolved.end.strftime('%H:%M')}"
        )
    call += ")"
    parts = [
        f"Khoảng thời gian đã resolve từ câu hỏi: «{resolved.label}».",
        f"Gọi {call}.",
    ]
    if resolved.from_date and resolved.to_date:
        parts.append(
            f"(khoảng nhiều ngày: fromDate={resolved.from_date.isoformat()} "
            f"toDate={resolved.to_date.isoformat()} - ưu tiên count từng ngày hoặc list)."
        )
    parts.append(
        "Đếm theo ngày lịch registerDateOnline. Không được nói sai ngày (vd. hôm qua ≠ hôm nay)."
    )
    return " ".join(parts)
