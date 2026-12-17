"""Copy câu đếm: ngày resolve, 0 lượt không bảng trống, giờ, không jargon API."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from cuong_agent.cms.answer_guard import finalize_staff_answer
from cuong_agent.cms.answer_lint import answer_api_jargon_hits, answer_contains_api_jargon
from cuong_agent.cms.counts import build_registration_count
from cuong_agent.dates import format_clock, strip_fractional_clock
from cuong_agent.testing.inprocess_cms import FakeCmsBackend

TZ = "Asia/Ho_Chi_Minh"


def _payload(day: date, **kwargs: object) -> dict:
    items = FakeCmsBackend()._registrations_for_date(day.isoformat())
    return build_registration_count(items, day=day, tz_name=TZ, **kwargs).to_dict()


def test_hom_qua_states_resolved_date() -> None:
    payload = _payload(date(2026, 12, 13))
    out = finalize_staff_answer(
        "5 lượt",
        [("count_registrations", payload)],
        user_text="Hôm qua có bao nhiêu xe đăng ký?",
    )
    assert "Hôm qua (13/12/2026)" in out
    assert not answer_contains_api_jargon(out), answer_api_jargon_hits(out)


def test_hom_nay_and_ngay_13_12() -> None:
    payload = _payload(date(2026, 12, 13))
    nay = finalize_staff_answer(
        "5 lượt",
        [("count_registrations", payload)],
        user_text="Hôm nay có bao nhiêu lượt đăng ký?",
    )
    assert "Hôm nay (13/12/2026)" in nay
    ngay = finalize_staff_answer(
        "5 lượt",
        [("count_registrations", payload)],
        user_text="Ngày 13/12 có bao nhiêu xe đăng ký?",
    )
    assert "Ngày 13/12/2026" in ngay
    assert not answer_contains_api_jargon(ngay)


def test_zero_luot_has_no_dash_row() -> None:
    items = FakeCmsBackend()._registrations_for_date("2026-12-12")
    result = build_registration_count(
        items, day=date(2026, 12, 12), from_time="01:00", to_time="11:00", tz_name=TZ
    )
    md = result.summary_markdown()
    assert "0 lượt" in md
    assert "| - | - | - |" not in md
    out = finalize_staff_answer(
        "0 lượt",
        [("count_registrations", result.to_dict())],
        user_text="Hôm qua từ 1h đến 11h sáng có bao nhiêu xe đăng ký?",
    )
    assert "0 lượt" in out
    assert "| - | - | - |" not in out
    assert "Hôm qua (12/12/2026)" in out
    assert "Tính theo giờ đăng ký từ 01:00 đến 11:00 ngày 12/12/2026" in out
    assert not answer_contains_api_jargon(out), answer_api_jargon_hits(out)


def test_clock_never_fractional() -> None:
    dt = datetime(2026, 12, 13, 21, 22, 50, 770000, tzinfo=ZoneInfo(TZ))
    assert format_clock(dt) == "21:22:50"
    assert "." not in format_clock(dt)
    assert strip_fractional_clock("Cân lúc 21:22:50.77") == "Cân lúc 21:22:50"
    items = [
        {
            "id": 1,
            "vehicleNumber": "51C90001",
            "flowStage": "registered",
            "registerDateOnline": "2026-12-13T21:22:50.77",
        }
    ]
    result = build_registration_count(items, day=date(2026, 12, 13), tz_name=TZ)
    assert result.rows[0].time == "21:22:50"
    out = finalize_staff_answer(
        "Lúc 21:22:50.77 có 1 lượt",
        [("count_registrations", result.to_dict())],
        user_text="Ngày 13/12 có bao nhiêu xe đăng ký?",
    )
    assert "21:22:50.77" not in out
    assert "21:22:50" in out


def test_footer_plain_vietnamese_full_day() -> None:
    payload = _payload(date(2026, 12, 12))
    assert payload["date_basis_vi"] == ("Tính theo giờ đăng ký từ 00:00 đến 23:59 ngày 12/12/2026")
    out = finalize_staff_answer(
        "12 lượt",
        [("count_registrations", payload)],
        user_text="Ngày 12/12/2026 có bao nhiêu xe đăng ký?",
    )
    assert "Tính theo giờ đăng ký từ 00:00 đến 23:59 ngày 12/12/2026" in out
    assert "registerDateOnline" not in out
    assert "date=" not in out
    assert not answer_contains_api_jargon(out), answer_api_jargon_hits(out)


def test_count_answer_no_model_restatement_of_rows() -> None:
    """Tool table wins: no LLM prose listing the same plates before the block."""
    payload = _payload(date(2026, 12, 13))
    md = str(payload.get("summaryMarkdown") or "")
    assert "| Biển số |" in md
    first_plate = (payload.get("rows") or [{}])[0].get("plate") or "30E45333"
    llm = (
        f"Hôm nay có {payload['trips']} lượt đăng ký và {payload['unique_plates']} xe khác nhau. "
        f"Cụ thể gồm {first_plate} và các xe khác như bảng dưới.\n\n{md}"
    )
    out = finalize_staff_answer(
        llm,
        [("count_registrations", payload)],
        user_text="hôm nay có bao nhiêu xe",
    )
    assert out.count("| Biển số |") == 1
    sep_lines = [
        ln for ln in out.splitlines() if ln.strip().startswith("|") and set(ln) <= set("|-: ")
    ]
    assert len(sep_lines) == 1
    before_table = out.split("| Biển số |", 1)[0]
    assert "Cụ thể" not in before_table
    assert "như bảng dưới" not in before_table
    # Lead is the injected period + tool headline, not a second free-form summary
    assert "Hôm nay (13/12/2026)" in before_table or payload["headlineVi"] in before_table
    assert first_plate in out
    assert not answer_contains_api_jargon(out), answer_api_jargon_hits(out)
