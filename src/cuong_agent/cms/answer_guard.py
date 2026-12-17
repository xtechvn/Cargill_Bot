"""Chặn / viết lại câu trả lời khi LLM bịa số liệu đếm đăng ký."""

from __future__ import annotations

import json
import re
from typing import Any

from cuong_agent.cms.answer_lint import answer_contains_api_jargon
from cuong_agent.cms.audio import (
    extract_audio_from_tools,
    extract_plate_from_text,
    is_audio_intent,
    render_audio_markdown,
)
from cuong_agent.cms.driver_identity import mask_plate, normalize_plate
from cuong_agent.cms.errors import (
    answer_looks_like_raw_cms_error,
    default_vi_for_code,
    strip_cms_error_jargon,
)
from cuong_agent.cms.mcp_unwrap import unwrap_mcp_text_blocks
from cuong_agent.cms.stages import STAGE_LABELS
from cuong_agent.cms.text_protect import map_unprotected
from cuong_agent.cms.vehicle_answer import (
    extract_vehicle_item,
    is_net_weight_intent,
    is_plate_info_intent,
    is_step_intent,
    render_vehicle_info_markdown,
)
from cuong_agent.cms.weights import NET_UNAVAILABLE_VI, resolve_net_weight_kg
from cuong_agent.dates import count_period_label, strip_fractional_clock

_LUOT = re.compile(r"(\d+)\s*lượt", re.IGNORECASE)
_XE = re.compile(r"(\d+)\s*xe(?:\s+khác\s+nhau)?", re.IGNORECASE)
_CHUYEN = re.compile(r"(\d+)\s*chuyến", re.IGNORECASE)

_COUNT_POS = (
    "bao nhiêu biển",
    "bao nhiêu xe",
    "bao nhiêu lượt",
    "số lượng xe",
    "số lượt",
    "lượt đăng ký",
    "xe đăng ký",
    "biển số xe đăng ký",
    "liệt kê đăng ký",
    "danh sách đăng ký",
    "danh sách xe đăng ký",
)
_COUNT_NEG = (
    "net weight",
    "netweight",
    "trọng lượng",
    "cân vào",
    "cân ra",
    "weigh-in",
    "weigh in",
    "kg",
    "máng",
    "trough",
    "obd",
    "đăng kiểm",
    "đang chờ",
    "theo bước",
    "bước nào",
    "đang ở bước",
    "thông tin biển",
    "thông tin xe",
    "cho tôi thông tin",
    "audio",
    "gọi cân",
    "gọi máng",
)

_DASHED_PLATE = re.compile(
    r"\b(\d{2}\s*[A-Za-zĐđ]{1,2}\s*[-.\s]+\s*\d{2,5}(?:\.\d{1,3})?)\b",
    re.IGNORECASE,
)

EMPTY_ANSWER_VI = "Không soạn được câu trả lời. Vui lòng hỏi lại."
NEED_TOOL_COUNT_VI = "Cần tra cứu số liệu đăng ký trước khi nêu số lượt/xe. Không được bịa số liệu."


def is_count_list_intent(text: str) -> bool:
    """True cho câu đếm/liệt kê đăng ký - không phải hỏi net/máng/bước/thông tin."""
    low = (text or "").lower()
    if not low.strip():
        return False
    if is_step_intent(text) or is_plate_info_intent(text) or is_audio_intent(text):
        return False
    neg = any(n in low for n in _COUNT_NEG)
    pos = any(p in low for p in _COUNT_POS)
    if neg and not pos:
        return False
    if "đăng ký" in low or "lượt" in low:
        return not neg
    return bool(pos and not neg)


def _unwrap(payload: Any) -> Any:
    payload = unwrap_mcp_text_blocks(payload)
    if (
        isinstance(payload, dict)
        and "data" in payload
        and ("success" in payload or "code" in payload)
    ):
        return payload.get("data")
    return payload


def parse_tool_json(content: Any) -> Any:
    if isinstance(content, (dict, list)):
        return _unwrap(content)
    if not isinstance(content, str):
        return None
    try:
        return _unwrap(json.loads(content))
    except json.JSONDecodeError:
        return _unwrap(content)


def extract_registration_summary(
    tool_results: list[tuple[str, Any]],
) -> dict[str, Any] | None:
    """Lấy summary từ count_registrations (ưu tiên) hoặc list_vehicles đã enrich."""
    for name, content in reversed(tool_results):
        if name not in {"count_registrations", "list_vehicles"}:
            continue
        parsed = parse_tool_json(content)
        if not isinstance(parsed, dict):
            continue
        if name == "count_registrations" and "trips" in parsed:
            return parsed
        if name == "list_vehicles" and (
            "countSummary" in parsed or "summaryMarkdown" in parsed or "trips" in parsed
        ):
            return parsed
    return None


def summary_numbers(payload: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    """(trips, unique_plates, filtered_or_missing)."""
    if "trips" in payload:
        trips = int(payload["trips"])
        unique = int(payload.get("unique_plates") or payload.get("uniquePlates") or 0)
        filt = payload.get("filtered_trips")
        if filt is None:
            filt = payload.get("filteredTripCount")
        return trips, unique, int(filt) if filt is not None else None
    cs = payload.get("countSummary")
    if isinstance(cs, dict):
        trips = int(cs.get("tripCount") or 0)
        unique = int(cs.get("uniquePlates") or 0)
        filt = cs.get("filteredTripCount")
        return trips, unique, int(filt) if filt is not None else None
    return None, None, None


def summary_markdown(payload: dict[str, Any]) -> str:
    md = payload.get("summaryMarkdown")
    if isinstance(md, str) and md.strip():
        return md.strip()
    headline = None
    cs = payload.get("countSummary")
    if isinstance(cs, dict):
        headline = cs.get("headlineVi")
    if not headline and "headlineVi" in payload:
        headline = payload.get("headlineVi")
    if not headline and "trips" in payload:
        trips, unique, _ = summary_numbers(payload)
        headline = f"{trips} lượt đăng ký, {unique} xe khác nhau"
    return str(headline or "").strip()


def claimed_numbers(text: str) -> tuple[int | None, int | None]:
    if not text:
        return None, None
    luot = None
    xe = None
    m = _LUOT.search(text)
    if m:
        luot = int(m.group(1))
    m2 = _XE.search(text)
    if m2:
        xe = int(m2.group(1))
    if luot is None:
        m3 = _CHUYEN.search(text)
        if m3:
            luot = int(m3.group(1))
    return luot, xe


def numbers_mismatch(text: str, payload: dict[str, Any]) -> bool:
    trips, unique, filtered = summary_numbers(payload)
    if trips is None:
        return False
    claim_trips, claim_xe = claimed_numbers(text)
    expected_trips = filtered if filtered is not None else trips
    if claim_trips is not None and claim_trips != expected_trips and claim_trips != trips:
        return True
    return bool(claim_xe is not None and unique is not None and claim_xe != unique)


def _collect_full_plates(tool_results: list[tuple[str, Any]]) -> list[str]:
    plates: list[str] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in {"plates", "fullPlates"} and isinstance(v, list):
                    for item in v:
                        if isinstance(item, str):
                            n = normalize_plate(item)
                            if n and "***" not in n:
                                plates.append(n)
                elif k in {
                    "vehicleNumber",
                    "VehicleNumber",
                    "plateNumber",
                    "plate",
                } and isinstance(v, str):
                    n = normalize_plate(v)
                    if n and "***" not in n:
                        plates.append(n)
                else:
                    walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    for _, content in tool_results:
        walk(parse_tool_json(content))
    # unique preserve order
    seen: set[str] = set()
    out: list[str] = []
    for p in plates:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def restore_full_plates(text: str, tool_results: list[tuple[str, Any]]) -> str:
    """Staff/driver demo: hiện biển đầy đủ, không 61C***72."""
    if not text:
        return text
    for plate in _collect_full_plates(tool_results):
        masked = mask_plate(plate)
        if masked and masked in text:
            text = text.replace(masked, plate)
    return text


def sanitize_raw_codes(text: str) -> str:
    """Đổi mã bước English → nhãn VI; bỏ qua URL / markdown / code / HTML."""
    if not text:
        return text

    def _chunk(chunk: str) -> str:
        out = chunk
        for code, label in STAGE_LABELS.items():
            out = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(code)}(?![A-Za-z0-9_])", label, out)
        out = re.sub(r"isOccupied\s*:\s*false", "Trống", out, flags=re.IGNORECASE)
        out = re.sub(r"isOccupied\s*:\s*true", "Đang có xe", out, flags=re.IGNORECASE)
        # Không để nhãn English "Net weight" lọt ra card/UI
        out = re.sub(r"\bNet\s*[Ww]eight\b", "Khối lượng hàng", out)
        return out

    return map_unprotected(text, _chunk)


def normalize_displayed_plates(text: str) -> str:
    """50H-182.57 / 50H 18257 → 50H18257 (không đụng URL)."""
    if not text:
        return text

    def _chunk(chunk: str) -> str:
        def repl(m: re.Match[str]) -> str:
            return normalize_plate(m.group(1)) or m.group(1)

        return _DASHED_PLATE.sub(repl, chunk)

    return map_unprotected(text, _chunk)


def _weight_payloads(tool_results: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for name, content in tool_results:
        if name not in {"get_vehicle_weights", "get_vehicle", "get_vehicle_by_plate"}:
            continue
        parsed = parse_tool_json(content)
        if isinstance(parsed, dict):
            if "items" in parsed and isinstance(parsed["items"], list):
                out.extend(x for x in parsed["items"] if isinstance(x, dict))
            else:
                out.append(parsed)
    return out


def rewrite_unavailable_net(
    text: str,
    tool_results: list[tuple[str, Any]],
    *,
    user_text: str = "",
) -> str:
    """
    Chỉ thay cả câu khi hỏi đúng net weight.
    Câu thông tin xe: giữ nguyên cấu trúc, chỉ sửa '0 kg' → 'chưa có'.
    """
    payloads = _weight_payloads(tool_results)
    item = extract_vehicle_item(tool_results, user_text=user_text)
    if item and item not in payloads:
        payloads = [*payloads, item]
    if not payloads:
        return text
    any_unavail = False
    for p in payloads:
        net = resolve_net_weight_kg(p)
        flag = p.get("netWeightAvailable")
        if net is None or flag is False:
            any_unavail = True
    if not any_unavail:
        return text
    has_zero = bool(
        re.search(r"\b0(\.0+)?\s*kg\b", text or "", flags=re.IGNORECASE) or "0 kg" in (text or "")
    )
    net_q = is_net_weight_intent(user_text)
    short_or_zero = has_zero or not text.strip() or "net" in (text or "").lower()
    if net_q and short_or_zero and (len((text or "").splitlines()) <= 2 or has_zero):
        return NET_UNAVAILABLE_VI
    if has_zero:
        text = re.sub(
            r"(?i)(?:net\s*weight\s*[:：]?\s*)?\b0(?:\.0+)?\s*kg\b",  # noqa: RUF001
            "chưa có",
            text or "",
        )
    return text


def _parse_tool_envelope(content: Any) -> dict[str, Any] | None:
    raw = unwrap_mcp_text_blocks(content)
    if isinstance(raw, str):
        try:
            raw = unwrap_mcp_text_blocks(json.loads(raw))
        except json.JSONDecodeError:
            return None
    return raw if isinstance(raw, dict) else None


def _tool_error_user_message(
    tool_results: list[tuple[str, Any]],
    *,
    user_text: str = "",
) -> str | None:
    """Lấy messageVi thân thiện từ tool success=false gần nhất (chỉ lượt cuối)."""
    for name, content in reversed(tool_results[-4:]):
        parsed = _parse_tool_envelope(content)
        if not isinstance(parsed, dict):
            continue
        if parsed.get("success") is not False:
            continue
        code = str(parsed.get("code") or "SERVER_ERROR")
        data = parsed.get("data") if isinstance(parsed.get("data"), dict) else {}
        msg = None
        if isinstance(data, dict):
            msg = data.get("messageVi")
        msg = msg or parsed.get("messageVi") or parsed.get("message")
        if isinstance(msg, str):
            msg = strip_cms_error_jargon(msg)
        if name == "get_vehicle_audio" and code in {"NOT_FOUND", "404"}:
            from cuong_agent.cms.audio import audio_not_found_vi

            plate = None
            if isinstance(data, dict):
                plate = data.get("plate") or data.get("vehicleNumber")
            plate = plate or parsed.get("plate") or extract_plate_from_text(user_text)
            return audio_not_found_vi(str(plate) if plate else None)
        if code == "AMBIGUOUS":
            from cuong_agent.cms.driver_identity import prefer_unmasked_plates

            plates_src = data if isinstance(data, dict) else {}
            plates = prefer_unmasked_plates(plates_src) if plates_src else []
            shown = [normalize_plate(p) or p for p in plates if "***" not in p]
            if not shown:
                shown = [normalize_plate(p) or p for p in plates]
            base = msg or default_vi_for_code("AMBIGUOUS")
            if shown:
                return f"{base} Biển số: {', '.join(shown)}."
            return base
        if msg and not answer_looks_like_raw_cms_error(msg):
            return msg
        return default_vi_for_code(code)
    return None


def finalize_staff_answer(
    llm_text: str,
    tool_results: list[tuple[str, Any]],
    *,
    user_text: str = "",
) -> str:
    """
    Chỉ gắn bảng đếm khi câu hỏi là count/list.
    LLM bịa số (không có tool count) → từ chối.
    """
    text = llm_text or ""
    audio_payload = extract_audio_from_tools(tool_results)
    vehicle_item = extract_vehicle_item(tool_results, user_text=user_text)
    step_q = is_step_intent(user_text)
    info_q = is_plate_info_intent(user_text)

    rendered_status = False
    for name, content in reversed(tool_results):
        if name != "driver_vehicle_status":
            continue
        parsed = parse_tool_json(content)
        if isinstance(parsed, dict) and parsed.get("success") is False:
            break
        if isinstance(parsed, dict) and (step_q or info_q):
            if step_q and isinstance(parsed.get("stepMarkdown"), str) and parsed["stepMarkdown"].strip():
                text = parsed["stepMarkdown"].strip()
                rendered_status = True
            elif isinstance(parsed.get("summaryMarkdown"), str) and parsed["summaryMarkdown"].strip():
                text = parsed["summaryMarkdown"].strip()
                rendered_status = True
        break

    # AMBIGUOUS (phone trùng nhiều biển): luôn liệt kê biển chuẩn hóa từ tool
    ambig_msg = None
    for _name, content in reversed(tool_results[-4:]):
        env = _parse_tool_envelope(content)
        if isinstance(env, dict) and env.get("success") is False and env.get("code") == "AMBIGUOUS":
            ambig_msg = _tool_error_user_message(tool_results, user_text=user_text)
            break
    if ambig_msg:
        text = ambig_msg
    elif rendered_status:
        pass
    elif audio_payload is not None and (is_audio_intent(user_text) or audio_payload):
        # Always prefer code-rendered audio Markdown when tool ran
        md = audio_payload.get("summaryMarkdown")
        if isinstance(md, str) and md.strip() and not audio_payload.get("_error"):
            text = md.strip()
        else:
            # Bảo đảm biển từ câu hỏi khi 404 thiếu plate trong payload
            if audio_payload.get("_error") and not audio_payload.get("plate"):
                plate = extract_plate_from_text(user_text)
                if plate:
                    audio_payload = {**audio_payload, "plate": plate}
            text = render_audio_markdown(audio_payload)
    elif vehicle_item is not None and (step_q or info_q):
        text = render_vehicle_info_markdown(vehicle_item, step_only=step_q and not info_q)
    else:
        count_intent = is_count_list_intent(user_text)
        payload = extract_registration_summary(tool_results) if count_intent else None

        if count_intent:
            if payload is None:
                if claimed_numbers(text) != (None, None):
                    return NEED_TOOL_COUNT_VI
            else:
                md = summary_markdown(payload)
                if md:
                    basis = payload.get("date_basis_vi") or payload.get("dateBasisVi")
                    if isinstance(basis, str) and basis.strip() and basis not in md:
                        md = f"{md}\n\n_{basis.strip()}_"
                    md = _inject_count_period(md, payload, user_text)
                    # Deterministic: lead (period + headline) is already in md.
                    # Never prepend the model's restatement of the same rows/counts.
                    text = md
        elif vehicle_item is not None and (
            answer_looks_like_raw_cms_error(text)
            or (
                is_net_weight_intent(user_text) is False
                and (
                    "Net Weight chưa có" in (text or "")
                    or "Khối lượng hàng chưa có" in (text or "")
                )
            )
        ):
            # LLM / rewrite cũ chỉ còn câu net — khôi phục thông tin xe
            text = render_vehicle_info_markdown(vehicle_item, step_only=False)

    if answer_looks_like_raw_cms_error(text) or answer_contains_api_jargon(text):
        friendly = _tool_error_user_message(tool_results, user_text=user_text)
        text = friendly or (strip_cms_error_jargon(text) or EMPTY_ANSWER_VI)

    text = rewrite_unavailable_net(text, tool_results, user_text=user_text)
    # Sau rewrite net: nếu câu thông tin bị rút còn mỗi dòng net → render lại
    if (
        vehicle_item is not None
        and (info_q or (not is_net_weight_intent(user_text) and not step_q))
        and text.strip() == NET_UNAVAILABLE_VI
    ):
        text = render_vehicle_info_markdown(vehicle_item, step_only=False)
    text = restore_full_plates(text, tool_results)
    text = normalize_displayed_plates(text)
    text = sanitize_raw_codes(text)
    text = strip_fractional_clock(text)
    text = strip_cms_error_jargon(text)
    if answer_contains_api_jargon(text) or answer_looks_like_raw_cms_error(text):
        friendly = _tool_error_user_message(tool_results, user_text=user_text)
        text = friendly or EMPTY_ANSWER_VI
    if not text.strip():
        return EMPTY_ANSWER_VI
    return text


def _inject_count_period(md: str, payload: dict[str, Any], user_text: str) -> str:
    date_iso = payload.get("date") or payload.get("dateIso")
    cs = payload.get("countSummary")
    if not date_iso and isinstance(cs, dict):
        date_iso = cs.get("dateIso") or cs.get("date")
    if not date_iso:
        return md
    lead = count_period_label(user_text, str(date_iso))
    if lead in md:
        return md
    lines = md.splitlines()
    if lines and lines[0].startswith("**") and lines[0].endswith("**"):
        inner = lines[0][2:-2]
        lines[0] = f"**{lead}: {inner}**"
        return "\n".join(lines)
    return f"{lead}\n\n{md}"
