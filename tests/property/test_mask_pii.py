"""Property tests: mask_pii không để lộ biển số / SĐT."""

from __future__ import annotations

import re

from hypothesis import given
from hypothesis import strategies as st

from cuong_agent.unanswered.mask import mask_pii, normalize_for_cluster

_PLATE_LIKE = re.compile(r"\d{2}\s*[A-Za-zĐđ]{1,2}\s*[-\s.]?\s*\d{3,5}")
_PHONE_LIKE = re.compile(r"(?:\+?84|0)\d{8,11}")


@given(
    plate_digits=st.integers(min_value=10000, max_value=99999),
    phone_tail=st.integers(min_value=10_000_000, max_value=99_999_999),
)
def test_mask_removes_plate_and_phone(plate_digits: int, phone_tail: int) -> None:
    plate = f"51C-{plate_digits}"
    phone = f"09{phone_tail}"  # 10 chu so
    text = f"Xe {plate} SDT {phone} hoi gio can"
    masked = mask_pii(text)
    assert plate not in masked
    assert phone not in masked
    assert "[BIEN_SO]" in masked
    assert "[SDT]" in masked
    assert not _PLATE_LIKE.search(masked)
    assert not _PHONE_LIKE.search(masked)


@given(st.text(min_size=0, max_size=80))
def test_normalize_stable_and_masked(text: str) -> None:
    a = normalize_for_cluster(text)
    b = normalize_for_cluster(text)
    assert a == b
    assert "090" not in a or "[sdt]" in a.lower() or "sđt" in text.lower()
