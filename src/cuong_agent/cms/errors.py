"""Lỗi CMS — message tiếng Việt cho người dùng (không lộ code/HTTP)."""

from __future__ import annotations

import re
from typing import Any

_CODE_IN_BRACKETS = re.compile(r"\[[A-Z]{2,}(?:_[A-Z0-9]+)+\]")
_HTTP_STATUS = re.compile(r"\bHTTP\s*\d{3}\b", re.IGNORECASE)
_LOI_CMS = re.compile(r"Lỗi\s*CMS\s*", re.IGNORECASE)
_SCREAMING = re.compile(r"\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b")


def _message_vi_from_data(data: Any) -> str | None:
    if isinstance(data, dict):
        for key in ("messageVi", "message_vi", "userMessage"):
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def default_vi_for_code(code: str, *, status_code: int = 500) -> str:
    mapping = {
        "UNAUTHORIZED": "Thiếu hoặc sai API key.",
        "AUTH_NOT_CONFIGURED": "Hệ thống chưa cấu hình kết nối CMS.",
        "FORBIDDEN": "Không có quyền thực hiện thao tác này.",
        "NOT_FOUND": "Không tìm thấy dữ liệu phù hợp.",
        "VALIDATION_ERROR": "Thông tin gửi lên chưa hợp lệ. Vui lòng kiểm tra lại.",
        "BUSINESS_RULE": "Không thực hiện được theo quy tắc nghiệp vụ.",
        "INVALID_TYPE": "Loại cập nhật trạng thái không hợp lệ.",
        "AMBIGUOUS": "Có nhiều xe trùng thông tin. Vui lòng cung cấp biển số.",
        "WEIGHTS_UNAVAILABLE": "Chưa có dữ liệu trọng lượng trên CMS.",
        "SERVER_ERROR": "Hệ thống đang gặp sự cố. Vui lòng thử lại sau.",
    }
    if code in mapping:
        return mapping[code]
    del status_code  # never leak HTTP status into user text
    return "Không lấy được dữ liệu. Vui lòng thử lại."


_VI_CHARS = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.I)


def strip_cms_error_jargon(text: str) -> str:
    """Gỡ 'Lỗi CMS', [NOT_FOUND], HTTP 404 khỏi chuỗi trả lời.

    Không đụng xuống dòng. Chỉ gộp khoảng trắng/tab thừa khi thực sự đã strip.
    Bỏ qua URL / markdown link / code / HTML.
    """
    if not text:
        return text
    from cuong_agent.cms.text_protect import map_unprotected

    changed = False

    def _strip_chunk(chunk: str) -> str:
        nonlocal changed
        before = chunk
        out = _LOI_CMS.sub("", chunk)
        out = _CODE_IN_BRACKETS.sub("", out)
        out = _HTTP_STATUS.sub("", out)
        out = _SCREAMING.sub("", out)
        out = re.sub(r"\(\s*\)", "", out)
        if out != before:
            changed = True
            out = re.sub(r"[ \t]{2,}", " ", out)
            out = re.sub(r"[ \t]+:[ \t]*", ": ", out)
        return out

    out = map_unprotected(text, _strip_chunk)
    if not changed:
        return text
    # Chỉ trim khoảng trắng đầu/cuối từng dòng — giữ \n\n
    lines = out.split("\n")
    lines = [ln.strip(" :-") for ln in lines]
    return "\n".join(lines).strip("\n")


def _looks_like_user_vi(text: str) -> bool:
    if not text or len(text) < 8:
        return False
    if _VI_CHARS.search(text):
        return True
    # Cho phép câu Việt không dấu đủ dài (ít nhất vài từ)
    return len(text.split()) >= 4 and not re.search(r"\bHTTP\b", text, re.I)


class CmsApiError(Exception):
    """Lỗi envelope hoặc HTTP từ CMS chatbot API."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SERVER_ERROR",
        status_code: int = 500,
        data: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.data = data

    def to_user_message(self) -> str:
        """Câu tiếng Việt cho người dùng — không code, không HTTP."""
        from_data = _message_vi_from_data(self.data)
        if from_data and not answer_looks_like_raw_cms_error(from_data):
            return from_data
        raw = (self.message or "").strip()
        if answer_looks_like_raw_cms_error(raw):
            cleaned = strip_cms_error_jargon(raw)
            if cleaned and _looks_like_user_vi(cleaned) and not answer_looks_like_raw_cms_error(cleaned):
                return cleaned
            return default_vi_for_code(self.code, status_code=self.status_code)
        if raw and not answer_looks_like_raw_cms_error(raw):
            return raw
        return default_vi_for_code(self.code, status_code=self.status_code)

    def to_llm_message(self) -> str:
        """
        Gợi ý cho model / tool JSON — vẫn không in Lỗi CMS / HTTP / [CODE].
        AMBIGUOUS: kèm biển (ưu tiên đầy đủ) để hỏi lại.
        """
        if self.code == "AMBIGUOUS":
            plates: list[str] = []
            phones: list[str] = []
            if isinstance(self.data, dict):
                from cuong_agent.cms.driver_identity import (
                    prefer_unmasked_phones,
                    prefer_unmasked_plates,
                )

                plates = prefer_unmasked_plates(self.data)
                phones = prefer_unmasked_phones(self.data)
            msg_vi = self.to_user_message()
            from cuong_agent.cms.driver_identity import normalize_plate

            unmasked = [p for p in plates if "***" not in p]
            raw_shown = unmasked or plates
            shown = [normalize_plate(p) or p for p in raw_shown]
            # unique preserve order
            dedup: list[str] = []
            seen: set[str] = set()
            for p in shown:
                if p and p not in seen:
                    seen.add(p)
                    dedup.append(p)
            plate_hint = f" Biển số: {', '.join(dedup)}." if dedup else ""
            phone_hint = f" SĐT: {', '.join(phones)}." if phones else ""
            return (
                f"{msg_vi}{plate_hint}{phone_hint} "
                "Hãy hỏi người dùng cung cấp biển số rồi gọi lại tool với plate."
            )
        return self.to_user_message()


def answer_looks_like_raw_cms_error(text: str) -> bool:
    if not text:
        return False
    from cuong_agent.cms.text_protect import unprotected_search

    if unprotected_search(_LOI_CMS, text):
        return True
    if unprotected_search(_HTTP_STATUS, text):
        return True
    if unprotected_search(_CODE_IN_BRACKETS, text):
        return True
    return bool(unprotected_search(_SCREAMING, text))


class CmsAuthError(CmsApiError):
    """401 - thiếu/sai API key."""

    def __init__(
        self, message: str = "Thiếu hoặc sai API key CMS.", *, code: str = "UNAUTHORIZED"
    ) -> None:
        super().__init__(message, code=code, status_code=401)


class CmsForbiddenError(CmsApiError):
    """403 - key không có quyền write."""

    def __init__(
        self,
        message: str = "API key không có quyền ghi (cần quyền write).",
        *,
        code: str = "FORBIDDEN",
    ) -> None:
        super().__init__(message, code=code, status_code=403)
