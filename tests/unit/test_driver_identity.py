"""Unit tests cho chuẩn hóa nhận diện tài xế (CMS PR #4)."""

from __future__ import annotations

from cuong_agent.cms.driver_identity import (
    AMBIGUOUS_VI,
    MISSING_IDENTITY_VI,
    PHONE_FORMAT_VI,
    ambiguous_payload,
    mask_plate,
    normalize_phone_last4,
    normalize_plate,
    prefer_unmasked_phones,
    prefer_unmasked_plates,
    validate_driver_identity,
)


def test_normalize_plate() -> None:
    assert normalize_plate("61C-12345") == "61C12345"
    assert normalize_plate(" 61c 12345 ") == "61C12345"
    assert normalize_plate(None) == ""


def test_normalize_phone_last4() -> None:
    assert normalize_phone_last4("4567") == "4567"
    assert normalize_phone_last4(" 45-67 ") == "4567"
    assert normalize_phone_last4("123") is None
    assert normalize_phone_last4(None) is None


def test_mask_plate() -> None:
    assert mask_plate("30G57371") == "30G***71"
    assert mask_plate("61C-12345") == "61C***45"


def test_validate_neither() -> None:
    ok, err, p, last4 = validate_driver_identity(None, None)
    assert not ok and err == MISSING_IDENTITY_VI and p == "" and last4 is None


def test_validate_bad_phone() -> None:
    ok, err, _, _ = validate_driver_identity(None, "12")
    assert not ok and err == PHONE_FORMAT_VI


def test_validate_plate_only() -> None:
    ok, err, p, last4 = validate_driver_identity("61C-12345", None)
    assert ok and err is None and p == "61C12345" and last4 is None


def test_validate_phone_only() -> None:
    ok, err, p, last4 = validate_driver_identity(None, "4567")
    assert ok and err is None and p == "" and last4 == "4567"


def test_ambiguous_payload_shape() -> None:
    data = ambiguous_payload(["30G***71", "61C***45"])
    assert data == {
        "matchStatus": "ambiguous",
        "matchCount": 2,
        "maskedPlates": ["30G***71", "61C***45"],
        "messageVi": AMBIGUOUS_VI,
    }


def test_prefer_unmasked_plates_and_phones() -> None:
    data = ambiguous_payload(
        ["30G***71", "61C***45"],
        plates=["30G57371", "61C12345"],
        phones=["0901234567"],
    )
    assert prefer_unmasked_plates(data) == ["30G57371", "61C12345"]
    assert prefer_unmasked_phones(data) == ["0901234567"]
    masked_only = {"maskedPlates": ["30G***71"]}
    assert prefer_unmasked_plates(masked_only) == ["30G***71"]
