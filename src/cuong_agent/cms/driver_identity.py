"""Chuẩn hóa nhận diện tài xế + payload AMBIGUOUS (khớp CMS PR #4)."""

from __future__ import annotations

from typing import Any, Literal

MISSING_IDENTITY_VI = "Cần biển số (plate) hoặc 4 số cuối SĐT (phoneLast4)"
AMBIGUOUS_VI = "Có nhiều xe trùng 4 số cuối SĐT. Vui lòng cung cấp biển số."
NOT_FOUND_VI = "Không tìm thấy xe phù hợp"
PHONE_FORMAT_VI = "phoneLast4 phải đúng 4 chữ số"


def normalize_plate(plate: str | None) -> str:
    if not plate:
        return ""
    return "".join(c for c in plate.upper() if c.isalnum())


def normalize_phone_last4(phone_last4: str | None) -> str | None:
    if phone_last4 is None or not str(phone_last4).strip():
        return None
    digits = "".join(c for c in str(phone_last4) if c.isdigit())
    if len(digits) != 4:
        return None
    return digits


def mask_plate(plate: str) -> str:
    """61C12345 / 30G57371 → 61C***45 / 30G***71."""
    n = normalize_plate(plate)
    if len(n) < 5:
        return f"{n[:1]}***{n[-1:]}" if n else "***"
    return f"{n[:3]}***{n[-2:]}"


def validate_driver_identity(
    plate: str | None, phone_last4: str | None
) -> tuple[bool, str | None, str, str | None]:
    """
    Returns (ok, error_vi, normalized_plate, normalized_last4).
    ok=False → VALIDATION_ERROR.
    """
    norm_plate = normalize_plate(plate)
    raw_phone = (phone_last4 or "").strip()
    has_plate = bool(norm_plate)
    has_phone_input = bool(raw_phone)
    if not has_plate and not has_phone_input:
        return False, MISSING_IDENTITY_VI, "", None
    last4: str | None = None
    if has_phone_input:
        last4 = normalize_phone_last4(phone_last4)
        if last4 is None:
            return False, PHONE_FORMAT_VI, norm_plate, None
    return True, None, norm_plate, last4


def _str_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if str(x).strip()]


def prefer_unmasked_plates(data: dict[str, Any]) -> list[str]:
    """CMS sắp trả plates[] đầy đủ cạnh maskedPlates — ưu tiên biển không che."""
    for key in ("plates", "fullPlates"):
        vals = _str_list(data.get(key))
        if vals and any("***" not in v for v in vals):
            return vals
    return _str_list(data.get("maskedPlates"))


def prefer_unmasked_phones(data: dict[str, Any]) -> list[str]:
    """Ưu tiên phones[] / phoneNumber đầy đủ khi CMS trả."""
    for key in ("phones", "phoneNumbers", "fullPhones"):
        vals = _str_list(data.get(key))
        if vals and any("***" not in v for v in vals):
            return vals
    one = data.get("phoneNumber") or data.get("phone")
    if isinstance(one, str) and one.strip() and "***" not in one:
        return [one.strip()]
    return _str_list(data.get("maskedPhones"))


def ambiguous_payload(
    masked_plates: list[str],
    *,
    plates: list[str] | None = None,
    phones: list[str] | None = None,
    message_vi: str = AMBIGUOUS_VI,
) -> dict[str, Any]:
    full = list(plates) if plates else []
    out: dict[str, Any] = {
        "matchStatus": "ambiguous",
        "matchCount": len(full) if full else len(masked_plates),
        "maskedPlates": list(masked_plates),
        "messageVi": message_vi,
    }
    if full:
        out["plates"] = full
    if phones:
        out["phones"] = list(phones)
    return out


DriverMatchStatus = Literal["found", "not_found", "ambiguous", "validation_error"]
