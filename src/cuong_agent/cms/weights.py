"""Định dạng trọng lượng CMS (kg). Net ≠ weigh-out - weigh-in."""

from __future__ import annotations

from typing import Any

NET_UNAVAILABLE_VI = (
    "Khối lượng hàng chưa có trên CMS (chưa có OBD/giao hàng). Không suy từ cân vào/ra."
)


def format_kg_vi(value: float | int | None) -> str | None:
    """57702 → '57,702 kg'; thiếu → None."""
    if value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    as_int = round(n)
    grouped = f"{as_int:,}"
    return f"{grouped} kg"


def _as_float(raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def resolve_net_weight_kg(payload: dict[str, Any]) -> float | None:
    """
    Net weight chỉ lấy từ field net tường minh - KHÔNG bao giờ suy từ
    weigh-out - weigh-in.

    Ưu tiên: NetWeightKg / netWeightKg → ObdTotalKg / obdNetWeightTotal →
    tổng obdList[].netWeight / deliveries[].netWeightKg.
    Thiếu → None (tolerate absence).
    """

    def _delivery_rows() -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for list_key in (
            "obdList",
            "ObdList",
            "obdAttachments",
            "ObdAttachments",
            "deliveries",
            "Deliveries",
        ):
            raw = payload.get(list_key)
            if isinstance(raw, list):
                rows.extend(x for x in raw if isinstance(x, dict))
        return rows

    deliveries = _delivery_rows()
    for key in (
        "NetWeightKg",
        "netWeightKg",
        "ObdTotalKg",
        "obdNetWeightTotal",
        "ObdNetWeightTotal",
    ):
        n = _as_float(payload.get(key))
        if n is None:
            continue
        # 0 kg + không có dòng giao hàng → chưa có net (không nói "0 kg")
        if n == 0 and not deliveries:
            continue
        if n == 0:
            return None
        return n
    total = 0.0
    any_w = False
    for row in deliveries:
        w = _as_float(
            row.get("netWeightKg")
            or row.get("NetWeightKg")
            or row.get("netWeight")
            or row.get("NetWeight")
        )
        if w is None:
            continue
        total += w
        any_w = True
    if any_w and total > 0:
        return total
    return None


def _attach_kg_display(out: dict[str, Any], src_keys: tuple[str, ...], dest: str) -> None:
    for key in src_keys:
        n = _as_float(out.get(key))
        if n is not None:
            out[dest] = n
            out[f"{dest}Display"] = format_kg_vi(n)
            return


def weight_context_block(payload: dict[str, Any]) -> dict[str, Any]:
    """Gắn *Display cho net / weigh-in / weigh-out; nhắc nêu biển + chuyến/ngày."""
    out = dict(payload)
    net = resolve_net_weight_kg(payload)
    if net is not None:
        out["netWeightKg"] = net
        out["netWeightKgDisplay"] = format_kg_vi(net)
        out["netWeightAvailable"] = True
    else:
        out["netWeightAvailable"] = False
        out["netWeightUnavailableVi"] = NET_UNAVAILABLE_VI

    # Weigh-in / weigh-out là field riêng - không dùng để suy net
    _attach_kg_display(
        out,
        ("WeighInKg", "weighInKg", "vehicleWeightIn", "VehicleWeightIn", "weightIn"),
        "weighInKg",
    )
    _attach_kg_display(
        out,
        ("WeighOutKg", "weighOutKg", "vehicleWeightOut", "VehicleWeightOut", "weightOut"),
        "weighOutKg",
    )
    _attach_kg_display(out, ("ObdTotalKg", "obdNetWeightTotal", "ObdNetWeightTotal"), "obdTotalKg")

    plate = payload.get("vehicleNumber") or payload.get("VehicleNumber")
    reg = (
        payload.get("registerDateOnline")
        or payload.get("RegisterDateOnline")
        or payload.get("registrationTime")
    )
    out["_answer_rule"] = (
        "Khi trả lời trọng lượng/trạng thái: LUÔN nêu rõ biển số"
        + (f" {plate}" if plate else "")
        + " và chuyến/ngày đăng ký"
        + (f" ({reg})" if reg else "")
        + ". Net Weight = netWeightKgDisplay (từ OBD/NetWeightKg), "
        "KHÔNG = cân ra - cân vào. Weigh-in/out là số riêng."
    )
    return out


def enrich_weights_in_obj(obj: Any) -> Any:
    if isinstance(obj, list):
        return [enrich_weights_in_obj(x) for x in obj]
    if not isinstance(obj, dict):
        return obj
    if "data" in obj and ("success" in obj or "code" in obj):
        inner = enrich_weights_in_obj(obj.get("data"))
        out = dict(obj)
        out["data"] = inner
        return out
    items = obj.get("items")
    if isinstance(items, list):
        out = dict(obj)
        out["items"] = [weight_context_block(x) if isinstance(x, dict) else x for x in items]
        return out
    if any(
        k in obj
        for k in (
            "vehicleNumber",
            "VehicleNumber",
            "obdList",
            "obdAttachments",
            "obdNetWeightTotal",
            "netWeightKg",
            "NetWeightKg",
            "WeighInKg",
            "WeighOutKg",
            "deliveries",
            "troughs",
        )
    ):
        return weight_context_block(obj)
    return {k: enrich_weights_in_obj(v) for k, v in obj.items()}
