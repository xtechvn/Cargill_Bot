"""Che biển số / SĐT trước khi lưu log."""

from __future__ import annotations

import re

# Biển VN dạng 51C-12345 / 61C12345 / 51C 123.45
_PLATE = re.compile(
    r"\b\d{2}\s*[A-ZĐ]{1,2}\s*[-\s.]?\s*\d{3,5}\b",
    re.IGNORECASE,
)
_PHONE = re.compile(r"(?:\+?84|0)\d(?:[\d\s.\-]{6,12}\d|\d{7,10})")
_PHONE_LAST4 = re.compile(
    r"(?:(?:4\s*số\s*cuối|last\s*4|đuôi)\s*[:\s]*)(\d{4})\b",
    re.IGNORECASE,
)


def mask_pii(text: str) -> str:
    """Mask plates and phone numbers; keep structure for clustering."""
    out = _PLATE.sub("[BIEN_SO]", text)
    out = _PHONE.sub("[SDT]", out)
    out = _PHONE_LAST4.sub(r"4 số cuối [****]", out)
    return out


def normalize_for_cluster(text: str) -> str:
    """Chuẩn hóa deterministic để gom cụm câu hỏi tương tự."""
    t = mask_pii(text).lower().strip()
    t = re.sub(
        r"[^\w\s\[\]_àáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđ]+", " ", t
    )
    t = re.sub(r"\s+", " ", t).strip()
    # bỏ từ chức năng ngắn
    stop = {"à", "ơi", "nhé", "nha", "ạ", "giúp", "cho", "tôi", "mình", "xin", "hỏi"}
    tokens = [w for w in t.split() if w not in stop]
    return " ".join(tokens)
