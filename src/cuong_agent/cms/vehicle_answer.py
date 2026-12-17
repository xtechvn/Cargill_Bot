"""Câu trả lời deterministic cho thông tin xe / bước luồng."""

from __future__ import annotations

import json
import re
from typing import Any

from cuong_agent.cms.driver_identity import normalize_phone_last4, normalize_plate
from cuong_agent.cms.mcp_unwrap import unwrap_mcp_text_blocks
from cuong_agent.cms.stages import stage_label
from cuong_agent.cms.weights import format_kg_vi, resolve_net_weight_kg
from cuong_agent.dates import strip_fractional_clock

_INFO_POS = (
    "thông tin biển",
    "thong tin bien",
    "thông tin xe",
    "thong tin xe",
    "cho tôi thông tin",
    "cho toi thong tin",
    "chi tiết xe",
    "chi tiet xe",
    "tra cứu biển",
    "tra cuu bien",
)
_STEP_POS = (
    "đang ở bước",
    "dang o buoc",
    "bước nào",
    "buoc nao",
    "ở bước nào",
    "o buoc nao",
    "bước hiện tại",
    "buoc hien tai",
)
_NET_POS = (
    "net weight",
    "netweight",
    "trọng lượng tịnh",
    "trong luong tinh",
    "khối lượng tịnh",
    "khoi luong tinh",
)
_PHONE_LAST4 = re.compile(
    r"(?:(?:4\s*số\s*cuối|đuôi|duoi|sđt|sdt|điện\s*thoại|dien\s*thoai|phone)"
    r"[^\d]{0,24})(\d{4})\b"
    r"|\b(\d{4})\b(?=[^\d]{0,12}(?:sđt|sdt|điện\s*thoại|phone))",
    re.IGNORECASE,
)

_STAGE_CODES = frozenset(
    {
        "registered",
        "factory",
        "processing",
        "call_scale",
        "weighed_in",
        "trough",
        "weighed_out",
    }
)

_WEIGHT_KEYS = (
    "NetWeightKg",
    "netWeightKg",
    "ObdTotalKg",
    "obdNetWeightTotal",
    "WeighInKg",
    "WeighOutKg",
    "obdList",
    "obdAttachments",
    "deliveries",
)


def is_plate_info_intent(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in _INFO_POS)


def is_step_intent(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in _STEP_POS)


def is_net_weight_intent(text: str) -> bool:
    low = (text or "").lower()
    if any(p in low for p in _NET_POS):
        return True
    return bool("net" in low and ("kg" in low or "bao nhiêu" in low or "bao nhieu" in low))


def extract_phone_last4(text: str) -> str | None:
    """Lấy 4 số cuối SĐT từ câu hỏi người dùng."""
    if not text:
        return None
    m = _PHONE_LAST4.search(text)
    if not m:
        return None
    return m.group(1) or m.group(2)


def phone_last4_of(value: Any) -> str | None:
    """4 số cuối từ SĐT đầy đủ / đã che (lấy chữ số)."""
    if value is None:
        return None
    digits = "".join(c for c in str(value) if c.isdigit())
    if len(digits) < 4:
        return None
    return digits[-4:]


def normalize_reg_time(raw: Any) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    # 2026-12-09T08:21:20(.sss)(Z|+07:00)?
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})", s)
    if m:
        return f"{m.group(1)}T{m.group(2)}"
    m2 = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m2.group(1) if m2 else s


def _unwrap(payload: Any) -> Any:
    payload = unwrap_mcp_text_blocks(payload)
    if (
        isinstance(payload, dict)
        and "data" in payload
        and ("success" in payload or "code" in payload)
    ):
        if payload.get("success") is False:
            return payload  # giữ envelope lỗi (AMBIGUOUS…)
        return payload.get("data")
    return payload


def parse_vehicle_payload(content: Any) -> Any:
    if isinstance(content, (dict, list)):
        return _unwrap(content)
    if not isinstance(content, str):
        return None
    try:
        return _unwrap(json.loads(content))
    except json.JSONDecodeError:
        return _unwrap(content)


def _as_vehicle_dict(parsed: Any) -> dict[str, Any] | None:
    if not isinstance(parsed, dict):
        return None
    if parsed.get("success") is False:
        return None
    items = parsed.get("items")
    if isinstance(items, list) and items:
        first = items[0]
        return first if isinstance(first, dict) else None
    if parsed.get("vehicleNumber") or parsed.get("VehicleNumber") or parsed.get("plate"):
        return parsed
    if parsed.get("id") and parsed.get("found") is not False:
        return parsed
    return None


def _items_from_by_plate(parsed: Any) -> list[dict[str, Any]]:
    if not isinstance(parsed, dict):
        return []
    items = parsed.get("items")
    if isinstance(items, list):
        return [x for x in items if isinstance(x, dict)]
    if _as_vehicle_dict(parsed):
        return [parsed]
    return []


def vehicle_detail_incomplete(item: dict[str, Any] | None) -> bool:
    """True khi phone-resolve thiếu chi tiết chuyến (tài xế/SĐT/net) để enrich."""
    if not item:
        return True
    has_driver = bool(item.get("driverName") or item.get("DriverName"))
    has_phone = bool(item.get("phoneNumber") or item.get("phone") or item.get("PhoneNumber"))
    has_net = resolve_net_weight_kg(item) is not None
    # Có bước từ my-vehicle vẫn có thể thiếu tài xế/net → cần enrich theo phone
    return not (has_driver and has_phone) and not has_net


def vehicle_richness(item: dict[str, Any]) -> int:
    score = 0
    for key in (
        "flowStageLabel",
        "currentStageLabelVi",
        "flowStage",
        "driverName",
        "DriverName",
        "phoneNumber",
        "phone",
        "registerDateOnline",
        "registrationTime",
        "NetWeightKg",
        "netWeightKg",
        "obdList",
        "obdAttachments",
        "customerName",
        "WeighInKg",
    ):
        v = item.get(key)
        if v is None or v == "" or v == []:
            continue
        score += 1
    return score


def plate_from_vehicle_item(item: dict[str, Any] | None) -> str | None:
    if not item:
        return None
    raw = item.get("vehicleNumber") or item.get("VehicleNumber") or item.get("plate")
    if isinstance(raw, str) and raw.strip():
        return normalize_plate(raw) or None
    return None


def my_vehicle_stage(item: dict[str, Any]) -> str | None:
    for key in ("currentStageLabelVi", "flowStageLabel", "flowStage"):
        raw = item.get(key)
        if isinstance(raw, str) and raw.strip():
            if raw.strip().lower() in _STAGE_CODES:
                return stage_label(raw)
            return raw.strip()
    return None


def select_trip_for_phone(
    items: list[dict[str, Any]],
    phone_last4: str,
    *,
    registration_time: Any = None,
) -> dict[str, Any] | None:
    """
    Chọn chuyến khớp phone last-4 và/hoặc registrationTime từ get_my_vehicle.

    Không bao giờ fallback sang chuyến mới nhất của SĐT khác.
    """
    want = normalize_phone_last4(phone_last4) or (phone_last4 or "").strip()
    if not want or len(want) != 4:
        return None
    reg_want = normalize_reg_time(registration_time)

    phone_hits: list[dict[str, Any]] = []
    reg_hits: list[dict[str, Any]] = []
    both_hits: list[dict[str, Any]] = []
    for trip in items:
        t_phone = phone_last4_of(
            trip.get("phoneNumber") or trip.get("phone") or trip.get("PhoneNumber")
        )
        t_reg = normalize_reg_time(
            trip.get("registerDateOnline")
            or trip.get("RegisterDateOnline")
            or trip.get("registrationTime")
        )
        phone_ok = t_phone == want
        reg_ok = bool(reg_want and t_reg and t_reg == reg_want)
        if phone_ok and reg_ok:
            both_hits.append(trip)
        elif phone_ok:
            phone_hits.append(trip)
        elif reg_ok:
            reg_hits.append(trip)

    def _newest(rows: list[dict[str, Any]]) -> dict[str, Any]:
        return sorted(
            rows,
            key=lambda r: str(
                r.get("registerDateOnline")
                or r.get("registrationTime")
                or r.get("id")
                or ""
            ),
            reverse=True,
        )[0]

    if both_hits:
        return _newest(both_hits)
    if phone_hits:
        return _newest(phone_hits)
    if reg_hits:
        return _newest(reg_hits)
    return None


def enrich_phone_resolve(
    my_vehicle: dict[str, Any],
    by_plate: Any,
    phone_last4: str,
) -> dict[str, Any]:
    """
    Bước luôn lấy từ get_my_vehicle (currentStageLabelVi).
    Driver/phone/net/reg chi tiết từ chuyến khớp phone/reg — không lấy chuyến SĐT khác.
    """
    plate = plate_from_vehicle_item(my_vehicle) or ""
    stage = my_vehicle_stage(my_vehicle)
    reg = (
        my_vehicle.get("registrationTime")
        or my_vehicle.get("registerDateOnline")
        or my_vehicle.get("RegisterDateOnline")
    )
    by_parsed = parse_vehicle_payload(by_plate) if by_plate is not None else None
    items = _items_from_by_plate(by_parsed) if by_parsed is not None else []
    trip = select_trip_for_phone(items, phone_last4, registration_time=reg)

    out: dict[str, Any] = {
        "vehicleNumber": plate or my_vehicle.get("vehicleNumber"),
        "found": True,
        "_phoneLast4Query": normalize_phone_last4(phone_last4) or phone_last4,
        "_fromPhoneResolve": True,
    }
    if stage:
        out["currentStageLabelVi"] = stage
        out["flowStageLabel"] = stage
    if reg:
        out["registrationTime"] = reg

    if trip is None:
        out["_enrichMiss"] = True
        return out

    out["_enrichMiss"] = False
    out["id"] = trip.get("id") or my_vehicle.get("id")
    for key in (
        "driverName",
        "DriverName",
        "phoneNumber",
        "phone",
        "PhoneNumber",
        "customerName",
        "CustomerName",
        "registerDateOnline",
        "RegisterDateOnline",
        "flowStage",
    ):
        if trip.get(key) is not None and trip.get(key) != "":
            out[key] = trip[key]
    for key in _WEIGHT_KEYS:
        if key in trip:
            out[key] = trip[key]
    # Giữ bước từ my-vehicle (không ghi đè bằng B6 của chuyến khác)
    if stage:
        out["currentStageLabelVi"] = stage
        out["flowStageLabel"] = stage
    if reg and not out.get("registerDateOnline"):
        out["registerDateOnline"] = reg
    return out


def extract_vehicle_item(
    tool_results: list[tuple[str, Any]],
    *,
    user_text: str = "",
) -> dict[str, Any] | None:
    """
    Lấy item xe để render.

    Phone last-4: merge get_my_vehicle + chuyến khớp trong by-plate (không newest lệch SĐT).
    Plate lookup: chuyến mới nhất như trước.
    """
    phone_q = extract_phone_last4(user_text)
    my_raw: Any = None
    by_plate_raw: Any = None
    status_raw: Any = None
    other_candidates: list[tuple[int, int, dict[str, Any]]] = []

    preferred_names = (
        "driver_vehicle_status",
        "get_vehicle_by_plate",
        "get_vehicle",
        "get_vehicle_weights",
        "get_my_vehicle",
    )
    for name, content in tool_results:
        parsed = parse_vehicle_payload(content)
        if name == "driver_vehicle_status":
            item = _as_vehicle_dict(parsed)
            if item:
                status_raw = item
            continue
        if name == "get_my_vehicle":
            item = _as_vehicle_dict(parsed)
            if item:
                my_raw = item
            continue
        if name == "get_vehicle_by_plate":
            by_plate_raw = parsed
            continue
        if name in preferred_names:
            item = _as_vehicle_dict(parsed)
            if item:
                rank = preferred_names.index(name)
                other_candidates.append((vehicle_richness(item), -rank, item))

    if status_raw is not None:
        return status_raw

    if phone_q and my_raw is not None:
        return enrich_phone_resolve(my_raw, by_plate_raw, phone_q)

    # Plate / non-phone: ưu tiên payload giàu nhất (by-plate newest item OK)
    if by_plate_raw is not None:
        item = _as_vehicle_dict(by_plate_raw)
        if item:
            other_candidates.append((vehicle_richness(item), 0, item))
    if my_raw is not None and not phone_q:
        other_candidates.append((vehicle_richness(my_raw), -10, my_raw))

    if not other_candidates:
        return my_raw
    other_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return other_candidates[0][2]


def resolved_plate_needing_detail(tool_results: list[tuple[str, Any]]) -> str | None:
    """
    Sau get_my_vehicle (single match) nếu chưa có by-plate → trả biển để enrich.
    """
    sparse: dict[str, Any] | None = None
    has_by_plate = False
    has_status = False
    for name, content in tool_results:
        if name == "driver_vehicle_status":
            item = _as_vehicle_dict(parse_vehicle_payload(content))
            if item and not item.get("_enrichMiss") and my_vehicle_stage(item):
                has_status = True
        if name == "get_my_vehicle":
            item = _as_vehicle_dict(parse_vehicle_payload(content))
            if item:
                sparse = item
        if name in {"get_vehicle_by_plate", "get_vehicle"}:
            items = _items_from_by_plate(parse_vehicle_payload(content))
            if items:
                has_by_plate = True
    if has_status or has_by_plate or not sparse:
        return None
    return plate_from_vehicle_item(sparse)


def build_driver_vehicle_status(
    my_vehicle_payload: Any,
    by_plate_payload: Any,
    phone_last4: str,
) -> dict[str, Any]:
    """Hàm thuần: resolve+enrich → một object render được."""
    my = _as_vehicle_dict(parse_vehicle_payload(my_vehicle_payload))
    if my is None:
        # Có thể là envelope AMBIGUOUS / NOT_FOUND
        raw = parse_vehicle_payload(my_vehicle_payload)
        if isinstance(raw, dict):
            return raw
        return {"success": False, "code": "NOT_FOUND", "message": "Không tìm thấy xe phù hợp"}
    enriched = enrich_phone_resolve(my, by_plate_payload, phone_last4)
    return _attach_status_markdown(enriched)


def _attach_status_markdown(item: dict[str, Any]) -> dict[str, Any]:
    out = dict(item)
    out["summaryMarkdown"] = render_vehicle_info_markdown(out, step_only=False)
    out["stepMarkdown"] = render_vehicle_info_markdown(out, step_only=True)
    return out


def _newest_trip(items: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not items:
        return None
    return sorted(
        items,
        key=lambda r: str(
            r.get("registerDateOnline") or r.get("registrationTime") or r.get("id") or ""
        ),
        reverse=True,
    )[0]


def trip_as_status_item(trip: dict[str, Any]) -> dict[str, Any]:
    """Chuyến by-plate → object render (bước từ chính chuyến đó)."""
    out = dict(trip)
    stage = my_vehicle_stage(out)
    if stage:
        out["currentStageLabelVi"] = stage
        out["flowStageLabel"] = stage
    out["found"] = True
    out["_fromByPlateFallback"] = True
    return _attach_status_markdown(out)


def compose_driver_vehicle_status(
    *,
    plate: str | None,
    phone_last4: str | None,
    my_vehicle_result: Any,
    by_plate_result: Any | None = None,
    my_vehicle_phone_only: Any | None = None,
) -> dict[str, Any]:
    """
    Orchestrator deterministic cho driver_vehicle_status.

    - my-vehicle OK → enrich theo phone (nếu có) / newest by-plate
    - my-vehicle NOT_FOUND + có biển → fallback get_vehicle_by_plate
      (newest, hoặc chuyến khớp phone last-4)
    - plate+phone: nếu phone-only resolve cùng biển → dùng trip đó
    - plate+phone lệch biển / không có chuyến khớp SĐT → NOT_FOUND rõ ràng
    """
    last4 = normalize_phone_last4(phone_last4)
    plate_n = normalize_plate(plate) if plate else ""

    my = _as_vehicle_dict(parse_vehicle_payload(my_vehicle_result))
    if my is not None:
        my_plate = plate_from_vehicle_item(my) or plate_n
        by_parsed = parse_vehicle_payload(by_plate_result) if by_plate_result is not None else None
        if last4:
            return build_driver_vehicle_status(my, by_parsed if by_parsed is not None else {"items": []}, last4)
        items = _items_from_by_plate(by_parsed) if by_parsed is not None else []
        newest = _newest_trip(items)
        base = newest or my
        out = dict(base)
        out["found"] = True
        if my_plate:
            out["vehicleNumber"] = my_plate
        stage = my_vehicle_stage(my) or my_vehicle_stage(out)
        if stage:
            out["currentStageLabelVi"] = stage
            out["flowStageLabel"] = stage
        return _attach_status_markdown(out)

    # my-vehicle lỗi
    raw_err = parse_vehicle_payload(my_vehicle_result)
    if isinstance(raw_err, dict) and raw_err.get("success") is False:
        code = str(raw_err.get("code") or "")
        if code == "AMBIGUOUS":
            return raw_err if isinstance(raw_err, dict) else {"success": False, "code": "AMBIGUOUS"}
        if code != "NOT_FOUND":
            return raw_err if isinstance(raw_err, dict) else {
                "success": False,
                "code": code or "SERVER_ERROR",
                "message": "Không lấy được dữ liệu xe.",
            }

    # NOT_FOUND (hoặc không parse được) — demo: driver được tra bất kỳ biển qua by-plate
    if not plate_n:
        if isinstance(raw_err, dict):
            return raw_err
        return {
            "success": False,
            "code": "NOT_FOUND",
            "message": "Không tìm thấy xe phù hợp",
            "messageVi": "Không tìm thấy xe phù hợp",
        }

    by_parsed = parse_vehicle_payload(by_plate_result) if by_plate_result is not None else None
    items = _items_from_by_plate(by_parsed) if by_parsed is not None else []
    if not items:
        return {
            "success": False,
            "code": "NOT_FOUND",
            "message": f"Không tìm thấy xe biển {plate_n}",
            "messageVi": f"Không tìm thấy xe biển {plate_n}",
            "data": {"plate": plate_n},
        }

    # plate+phone: ưu tiên phone-only resolve nếu cùng biển
    if last4 and my_vehicle_phone_only is not None:
        phone_my = _as_vehicle_dict(parse_vehicle_payload(my_vehicle_phone_only))
        if phone_my is not None:
            phone_plate = plate_from_vehicle_item(phone_my)
            if phone_plate and phone_plate == plate_n:
                return build_driver_vehicle_status(phone_my, by_parsed, last4)
            if phone_plate and phone_plate != plate_n:
                return {
                    "success": False,
                    "code": "NOT_FOUND",
                    "message": (
                        f"Đuôi SĐT {last4} khớp biển {phone_plate}, không khớp biển {plate_n}."
                    ),
                    "messageVi": (
                        f"Đuôi SĐT {last4} khớp biển {phone_plate}, không khớp biển {plate_n}."
                    ),
                    "data": {
                        "plate": plate_n,
                        "phoneLast4": last4,
                        "resolvedPlate": phone_plate,
                    },
                }

    if last4:
        trip = select_trip_for_phone(items, last4)
        if trip is None:
            return {
                "success": False,
                "code": "NOT_FOUND",
                "message": (
                    f"Biển {plate_n} không có chuyến khớp đuôi SĐT {last4}."
                ),
                "messageVi": (
                    f"Biển {plate_n} không có chuyến khớp đuôi SĐT {last4}."
                ),
                "data": {"plate": plate_n, "phoneLast4": last4},
            }
        return trip_as_status_item(trip)

    # plate-only fallback: chuyến mới nhất
    newest = _newest_trip(items)
    assert newest is not None
    return trip_as_status_item(newest)


def _fmt_reg(raw: Any) -> str | None:
    if raw is None:
        return None
    s = strip_fractional_clock(str(raw).strip())
    if not s:
        return None
    m = re.match(
        r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?",
        s,
    )
    if m:
        y, mo, d, hh, mm, ss = m.groups()
        clock = f"{hh}:{mm}" + (f":{ss}" if ss else "")
        return f"{d}/{mo}/{y} {clock}"
    return s


def _stage_display(item: dict[str, Any]) -> str | None:
    stage_raw = (
        item.get("currentStageLabelVi") or item.get("flowStageLabel") or item.get("flowStage") or ""
    )
    if not isinstance(stage_raw, str) or not stage_raw.strip():
        return None
    if stage_raw.strip().lower() in _STAGE_CODES:
        return stage_label(stage_raw)
    return stage_raw.strip()


def render_vehicle_info_markdown(item: dict[str, Any], *, step_only: bool = False) -> str:
    plate = normalize_plate(
        str(item.get("vehicleNumber") or item.get("VehicleNumber") or item.get("plate") or "")
    )
    stage = _stage_display(item)
    phone_miss = bool(item.get("_enrichMiss") or item.get("_fromPhoneResolve"))
    missing = "chưa có" if phone_miss else "—"

    if step_only:
        if plate and stage:
            return f"Xe **{plate}** đang ở bước **{stage}**."
        if plate:
            return f"Xe **{plate}**: chưa lấy được bước hiện tại từ CMS."
        if stage:
            return f"Xe đang ở bước **{stage}**."
        return "Chưa lấy được bước hiện tại từ CMS."

    reg = _fmt_reg(
        item.get("registerDateOnline")
        or item.get("RegisterDateOnline")
        or item.get("registrationTime")
    )
    driver = item.get("driverName") or item.get("DriverName")
    phone = item.get("phoneNumber") or item.get("phone") or item.get("PhoneNumber")
    customer = item.get("customerName") or item.get("CustomerName")
    net = resolve_net_weight_kg(item)
    net_line = (format_kg_vi(net) or "chưa có") if net is not None else "chưa có"

    lines = [f"**Xe {plate or missing}**"]
    lines.append(f"- Bước hiện tại: {stage or missing}")
    lines.append(f"- Thời gian đăng ký: {reg or missing}")
    lines.append(f"- Tài xế: {driver or missing}")
    lines.append(f"- SĐT: {phone or missing}")
    if customer:
        lines.append(f"- Khách hàng: {customer}")
    lines.append(f"- Khối lượng hàng: {net_line}")
    return "\n".join(lines)
