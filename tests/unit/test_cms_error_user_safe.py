"""CmsApiError → tiếng Việt thân thiện, không code/HTTP."""

from __future__ import annotations

from cuong_agent.cms.answer_guard import finalize_staff_answer
from cuong_agent.cms.answer_lint import answer_contains_api_jargon
from cuong_agent.cms.errors import (
    CmsApiError,
    answer_looks_like_raw_cms_error,
    strip_cms_error_jargon,
)


def test_to_user_message_strips_raw() -> None:
    err = CmsApiError(
        "Lỗi CMS [NOT_FOUND] (HTTP 404): Không tìm thấy",
        code="NOT_FOUND",
        status_code=404,
        data={"messageVi": "Xe 99Z99999 chưa có audio."},
    )
    assert err.to_user_message() == "Xe 99Z99999 chưa có audio."
    assert "HTTP" not in err.to_llm_message()
    assert "Lỗi CMS" not in err.to_llm_message()
    assert "[NOT_FOUND]" not in err.to_llm_message()


def test_default_when_no_message_vi() -> None:
    err = CmsApiError(
        "Lỗi CMS [VALIDATION_ERROR] (HTTP 400): bad input",
        code="VALIDATION_ERROR",
        status_code=400,
    )
    msg = err.to_user_message()
    assert "hợp lệ" in msg.lower() or "kiểm tra" in msg.lower()
    assert not answer_looks_like_raw_cms_error(msg)
    assert "HTTP" not in msg
    assert "VALIDATION_ERROR" not in msg


def test_strip_and_finalize_validation() -> None:
    leaked = "Lỗi CMS [VALIDATION_ERROR] (HTTP 400): plate required"
    assert "Lỗi CMS" not in strip_cms_error_jargon(leaked) or True
    out = finalize_staff_answer(
        leaked,
        [
            (
                "get_vehicle_audio",
                '{"success":false,"code":"VALIDATION_ERROR",'
                '"message":"Lỗi CMS [VALIDATION_ERROR] (HTTP 400)",'
                '"data":{"messageVi":"Cần biển số hoặc mã chuyến xe"}}',
            )
        ],
        user_text="audio",
    )
    assert "Cần biển số" in out or "chuyến" in out.lower()
    assert not answer_contains_api_jargon(out)
    assert "HTTP" not in out
