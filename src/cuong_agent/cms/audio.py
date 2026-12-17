"""Audio gọi cân / gọi máng — parse CMS + Markdown deterministic."""

from __future__ import annotations

import re
from typing import Any

from cuong_agent.cms.driver_identity import normalize_plate
from cuong_agent.cms.mcp_unwrap import unwrap_mcp_text_blocks
from cuong_agent.dates import format_date_vi

AUDIO_UNREACHABLE_VI = "File audio đã lưu link nhưng hiện không mở được trên máy chủ"
AUDIO_NONE_VI = "Xe này chưa có audio."
_HISTORY_MAX = 5

_AUDIO_POS = (
    "audio",
    "gọi cân",
    "goi can",
    "gọi máng",
    "goi mang",
    "nghe audio",
    "link audio",
    "file audio",
    "bản ghi âm",
    "ban ghi am",
)
_THIS_PLATE = (
    "biển số xe này",
    "bien so xe nay",
    "xe này",
    "xe nay",
    "biển này",
    "bien nay",
    "của xe này",
    "cua xe nay",
)
_PLATE_RE = re.compile(
    r"\b(\d{2}\s*[A-Za-zĐđ]{1,2}\s*[-\s.]?\s*\d{3,5})\b",
    re.IGNORECASE,
)


def is_audio_intent(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in _AUDIO_POS)


def refers_to_this_vehicle(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in _THIS_PLATE)


def extract_plate_from_text(text: str) -> str | None:
    m = _PLATE_RE.search(text or "")
    if not m:
        return None
    return normalize_plate(m.group(1)) or None


def _as_bool(raw: Any) -> bool | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in {"true", "1", "yes", "ok"}:
            return True
        if s in {"false", "0", "no"}:
            return False
    return None


def _url_and_reachable(
    raw: Any, *, fallback_reachable: bool | None = None
) -> tuple[str | None, bool | None]:
    """Chấp nhận string URL hoặc {url/href, reachable}."""
    if raw is None:
        return None, fallback_reachable
    if isinstance(raw, str):
        u = raw.strip()
        return (u or None), fallback_reachable
    if isinstance(raw, dict):
        url = raw.get("url") or raw.get("href") or raw.get("audioUrl") or raw.get("link")
        if isinstance(url, str) and url.strip():
            r = _as_bool(raw.get("reachable"))
            if r is None:
                r = fallback_reachable
            return url.strip(), r
    return None, fallback_reachable


def parse_audio_payload(content: Any) -> dict[str, Any] | None:
    from cuong_agent.cms.errors import default_vi_for_code, strip_cms_error_jargon

    payload = unwrap_mcp_text_blocks(content)
    if isinstance(payload, str):
        import json

        try:
            payload = unwrap_mcp_text_blocks(json.loads(payload))
        except json.JSONDecodeError:
            return None
    if (
        isinstance(payload, dict)
        and "data" in payload
        and ("success" in payload or "code" in payload)
    ):
        if payload.get("success") is False:
            data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            code = str(payload.get("code") or "NOT_FOUND")
            msg = None
            if isinstance(data, dict):
                msg = data.get("messageVi")
            msg = msg or payload.get("messageVi") or payload.get("message")
            if isinstance(msg, str):
                msg = strip_cms_error_jargon(msg)
            plate = None
            if isinstance(data, dict):
                plate = data.get("plate") or data.get("vehicleNumber")
            if not plate:
                plate = payload.get("plate")
            return {
                "_error": True,
                "code": code,
                "messageVi": msg or default_vi_for_code(code),
                "plate": normalize_plate(str(plate)) if plate else None,
                "data": data,
            }
        payload = unwrap_mcp_text_blocks(payload.get("data"))
    if not isinstance(payload, dict):
        return None
    return payload


def _trip_urls(trip: dict[str, Any]) -> dict[str, Any]:
    scale_r = _as_bool(trip.get("scaleAudioReachable"))
    trough_r = _as_bool(trip.get("troughAudioReachable"))
    trough_no_r = _as_bool(trip.get("troughNumberAudioReachable"))
    scale_url, scale_ok = _url_and_reachable(trip.get("scaleAudioUrl"), fallback_reachable=scale_r)
    trough_url, trough_ok = _url_and_reachable(
        trip.get("troughAudioUrl"), fallback_reachable=trough_r
    )
    trough_no = trip.get("troughNo") or trip.get("troughNumber")
    trough_no_url, trough_no_ok = _url_and_reachable(
        trip.get("troughNumberAudioUrl"), fallback_reachable=trough_no_r
    )
    return {
        "vehicleInspectionId": trip.get("vehicleInspectionId") or trip.get("id"),
        "registerDate": trip.get("registerDate") or trip.get("registerDateOnline"),
        "scaleAudioUrl": scale_url,
        "scaleAudioReachable": scale_ok,
        "troughAudioUrl": trough_url,
        "troughAudioReachable": trough_ok,
        "troughNo": trough_no,
        "troughNumberAudioUrl": trough_no_url if trough_no is not None else None,
        "troughNumberAudioReachable": trough_no_ok if trough_no is not None else None,
    }


def _history_item(row: dict[str, Any]) -> dict[str, Any] | None:
    url, ok = _url_and_reachable(
        row.get("url") or row, fallback_reachable=_as_bool(row.get("reachable"))
    )
    if not url:
        return None
    kind = str(row.get("kind") or "").lower()
    if kind not in {"scale", "trough"}:
        kind = "trough" if "mang" in url.lower() or "trough" in url.lower() else "scale"
    return {
        "url": url,
        "kind": kind,
        "sourceInspectionId": row.get("sourceInspectionId"),
        "createdAt": row.get("createdAt") or row.get("registerDate"),
        "reachable": ok,
    }


def normalize_audio_response(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("_error"):
        return payload
    plate = normalize_plate(str(payload.get("plate") or payload.get("vehicleNumber") or ""))
    trips_raw = payload.get("trips") if isinstance(payload.get("trips"), list) else []
    trips = [_trip_urls(t) for t in trips_raw if isinstance(t, dict)]
    hist_raw = payload.get("history") if isinstance(payload.get("history"), list) else []
    history = []
    for h in hist_raw:
        if isinstance(h, dict):
            item = _history_item(h)
            if item:
                history.append(item)
    latest = payload.get("latest") if isinstance(payload.get("latest"), dict) else {}
    latest_scale, latest_scale_ok = _url_and_reachable(
        latest.get("scaleAudioUrl"),
        fallback_reachable=_as_bool(latest.get("scaleAudioReachable")),
    )
    latest_trough, latest_trough_ok = _url_and_reachable(
        latest.get("troughAudioUrl"),
        fallback_reachable=_as_bool(latest.get("troughAudioReachable")),
    )
    # Fallback latest từ trip đầu
    if not latest_scale and trips:
        latest_scale = trips[0].get("scaleAudioUrl")
        latest_scale_ok = trips[0].get("scaleAudioReachable")
    if not latest_trough and trips:
        latest_trough = trips[0].get("troughAudioUrl")
        latest_trough_ok = trips[0].get("troughAudioReachable")
    trough_no = latest.get("troughNo") or latest.get("troughNumber")
    trough_no_url, trough_no_ok = _url_and_reachable(
        latest.get("troughNumberAudioUrl"),
        fallback_reachable=_as_bool(latest.get("troughNumberAudioReachable")),
    )
    if trips:
        if trough_no is None:
            trough_no = trips[0].get("troughNo")
        if not trough_no_url:
            trough_no_url = trips[0].get("troughNumberAudioUrl")
            trough_no_ok = trips[0].get("troughNumberAudioReachable")
    return {
        "plate": plate,
        "trips": trips,
        "history": history,
        "latest": {
            "scaleAudioUrl": latest_scale,
            "scaleAudioReachable": latest_scale_ok,
            "troughAudioUrl": latest_trough,
            "troughAudioReachable": latest_trough_ok,
            "troughNo": trough_no,
            "troughNumberAudioUrl": trough_no_url,
            "troughNumberAudioReachable": trough_no_ok,
        },
        "messageVi": payload.get("messageVi"),
    }


def _fmt_day(raw: Any) -> str:
    if raw is None:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    # ISO date or datetime
    day = s[:10]
    try:
        y, m, d = (int(x) for x in day.split("-"))
        return format_date_vi(__import__("datetime").date(y, m, d))
    except ValueError:
        return s


def _link_line(label: str, url: str | None, reachable: bool | None) -> list[str]:
    if not url:
        return []
    lines = [f"**{label}:** [Nghe / mở link]({url})"]
    if reachable is False:
        lines.append(f"_{AUDIO_UNREACHABLE_VI}_")
    return lines


def audio_not_found_vi(plate: str | None) -> str:
    p = normalize_plate(plate) if plate else ""
    if p:
        return f"Xe {p} chưa có audio."
    return AUDIO_NONE_VI


def render_audio_markdown(payload: dict[str, Any]) -> str:
    """Câu trả lời người dùng — không lộ tên field API."""
    if payload.get("_error"):
        code = str(payload.get("code") or "")
        plate = payload.get("plate")
        if isinstance(payload.get("data"), dict) and not plate:
            plate = payload["data"].get("plate") or payload["data"].get("vehicleNumber")
        if (
            code in {"NOT_FOUND", "404"}
            or "chưa có audio" in str(payload.get("messageVi") or "").lower()
        ):
            return audio_not_found_vi(str(plate) if plate else None)
        msg = payload.get("messageVi") or audio_not_found_vi(str(plate) if plate else None)
        from cuong_agent.cms.errors import strip_cms_error_jargon

        return strip_cms_error_jargon(str(msg)) or audio_not_found_vi(str(plate) if plate else None)

    data = normalize_audio_response(payload)
    plate = data.get("plate") or "—"
    latest = data.get("latest") or {}
    scale = latest.get("scaleAudioUrl")
    trough = latest.get("troughAudioUrl")
    trough_no = latest.get("troughNo")
    trough_no_url = latest.get("troughNumberAudioUrl")

    lines: list[str] = [f"**Xe {plate}**", ""]
    has_any = bool(scale or trough or trough_no_url)
    if not has_any:
        return audio_not_found_vi(str(plate) if plate and plate != "—" else None)

    lines.extend(_link_line("Audio gọi cân", scale, latest.get("scaleAudioReachable")))
    lines.extend(_link_line("Audio gọi máng", trough, latest.get("troughAudioReachable")))
    if trough_no is not None and trough_no_url:
        lines.extend(
            _link_line(
                f"Audio số máng {trough_no}",
                trough_no_url,
                latest.get("troughNumberAudioReachable"),
            )
        )

    history = list(data.get("history") or [])[:_HISTORY_MAX]
    # Bỏ URL đã hiện ở latest
    shown = {u for u in (scale, trough, trough_no_url) if u}
    hist_lines: list[str] = []
    for h in history:
        url = h.get("url")
        if not url or url in shown:
            continue
        kind = "gọi cân" if h.get("kind") == "scale" else "gọi máng"
        day = _fmt_day(h.get("createdAt"))
        prefix = f"{day} · " if day else ""
        line = f"- {prefix}{kind}: [Nghe]({url})"
        if h.get("reachable") is False:
            line += f" — _{AUDIO_UNREACHABLE_VI}_"
        hist_lines.append(line)
        shown.add(url)
    if hist_lines:
        lines.append("")
        lines.append("**Các bản trước**")
        lines.extend(hist_lines)

    return "\n".join(lines).strip()


def extract_audio_from_tools(tool_results: list[tuple[str, Any]]) -> dict[str, Any] | None:
    for name, content in reversed(tool_results):
        if name != "get_vehicle_audio":
            continue
        parsed = parse_audio_payload(content)
        if parsed is not None:
            return parsed
    return None


def resolve_plate_from_context(
    user_text: str,
    *,
    messages: list[Any] | None = None,
    tool_results: list[tuple[str, Any]] | None = None,
) -> str | None:
    """Ưu tiên biển trong câu hỏi; với 'xe này' lấy từ lượt trước / tool trước."""
    direct = extract_plate_from_text(user_text)
    if direct and not refers_to_this_vehicle(user_text):
        return direct
    # "xe này" hoặc không có biển → tìm context
    if tool_results:
        for _name, content in reversed(tool_results):
            parsed = unwrap_mcp_text_blocks(content)
            if isinstance(parsed, str):
                import json

                try:
                    parsed = unwrap_mcp_text_blocks(json.loads(parsed))
                except json.JSONDecodeError:
                    continue
            if isinstance(parsed, dict) and "data" in parsed and "success" in parsed:
                parsed = parsed.get("data")
            plate = _plate_from_obj(parsed)
            if plate:
                return plate
    if messages:
        for msg in reversed(messages):
            content = getattr(msg, "content", "")
            text = content if isinstance(content, str) else str(content)
            # Skip current user message plate-less references
            p = extract_plate_from_text(text)
            if p:
                return p
    return direct


def _plate_from_obj(obj: Any) -> str | None:
    if isinstance(obj, dict):
        for key in ("plate", "vehicleNumber", "VehicleNumber", "plateNumber"):
            v = obj.get(key)
            if isinstance(v, str) and normalize_plate(v):
                n = normalize_plate(v)
                if n and "***" not in n:
                    return n
        for v in obj.values():
            found = _plate_from_obj(v)
            if found:
                return found
    elif isinstance(obj, list):
        for x in obj:
            found = _plate_from_obj(x)
            if found:
                return found
    return None
