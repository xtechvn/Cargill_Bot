"""Avg completion hours: never negative; sanitize CMS SP bug."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cuong_agent.cms.stages import annotate_and_enrich_tool_content
from cuong_agent.cms.stats import (
    AVG_HOURS_INSUFFICIENT_VI,
    average_completion_hours,
    enrich_stats_summary,
    format_avg_hours_vi,
    sanitize_avg_time_hours,
    trip_completion_hours,
)
from cuong_agent.testing.inprocess_cms import FakeCmsBackend


def test_sanitize_negative_cms_value() -> None:
    assert sanitize_avg_time_hours(-2.39) is None
    assert sanitize_avg_time_hours(1.2) == 1.2
    assert format_avg_hours_vi(None) == AVG_HOURS_INSUFFICIENT_VI
    assert "giờ" in format_avg_hours_vi(1.25)


def test_enrich_stats_clears_negative() -> None:
    out = enrich_stats_summary({"avgTimePerCompletedCarHour": -2.39, "totalCar": 10})
    assert out["avgTimePerCompletedCarHour"] is None
    assert out["avgTimePerCompletedCarHourLabelVi"] == AVG_HOURS_INSUFFICIENT_VI


def test_trip_skips_end_before_start() -> None:
    bad = {
        "registerDateOnline": "2026-12-14T10:00:00",
        "vehicleWeighingTimeComplete": "2026-12-14T08:00:00",
    }
    assert trip_completion_hours(bad) is None
    good = {
        "registerDateOnline": "2026-12-14T08:00:00",
        "vehicleWeighingTimeComplete": "2026-12-14T10:24:00",
    }
    h = trip_completion_hours(good)
    assert h is not None and h == pytest.approx(2.4)


def test_average_only_valid_trips() -> None:
    trips = [
        {
            "registerDateOnline": "2026-12-14T08:00:00",
            "vehicleWeighingTimeComplete": "2026-12-14T10:00:00",
        },
        {
            "registerDateOnline": "2026-12-14T10:00:00",
            "vehicleWeighingTimeComplete": "2026-12-14T08:00:00",  # inverted
        },
        {
            "registerDateOnline": "2026-12-14T09:00:00",
            # missing end
        },
    ]
    avg = average_completion_hours(trips)
    assert avg == pytest.approx(2.0)
    assert avg is not None and avg >= 0


def test_average_none_when_no_valid() -> None:
    assert average_completion_hours([]) is None
    assert (
        average_completion_hours(
            [
                {
                    "registerDateOnline": "2026-12-14T10:00:00",
                    "vehicleWeighingTimeComplete": "2026-12-14T08:00:00",
                }
            ]
        )
        is None
    )


def test_fake_cms_stats_sanitized() -> None:
    raw = json.loads(FakeCmsBackend().get_stats_summary())
    assert raw.get("avgTimePerCompletedCarHour") is None
    assert raw.get("avgTimePerCompletedCarHourLabelVi") == AVG_HOURS_INSUFFICIENT_VI


def test_annotate_enrich_sanitizes_stats_envelope() -> None:
    payload = json.dumps(
        {
            "success": True,
            "data": {"avgTimePerCompletedCarHour": -2.39, "totalCarCompleted": 5},
        },
        ensure_ascii=False,
    )
    out = json.loads(annotate_and_enrich_tool_content(payload))
    assert out["data"]["avgTimePerCompletedCarHour"] is None
    assert "chưa đủ dữ liệu" in out["data"]["avgTimePerCompletedCarHourLabelVi"]


@given(
    st.lists(
        st.fixed_dictionaries(
            {
                "registerDateOnline": st.sampled_from(
                    [
                        "2026-12-14T08:00:00",
                        "2026-12-14T09:30:00",
                        "2026-12-13T23:00:00",
                    ]
                ),
                "vehicleWeighingTimeComplete": st.sampled_from(
                    [
                        "2026-12-14T07:00:00",
                        "2026-12-14T10:00:00",
                        "2026-12-14T12:15:00",
                        "2026-12-15T01:00:00",
                    ]
                ),
            }
        ),
        max_size=20,
    )
)
def test_property_average_never_negative(trips: list[dict[str, str]]) -> None:
    avg = average_completion_hours(trips)
    if avg is not None:
        assert avg >= 0.0
    label = format_avg_hours_vi(avg)
    assert "-" not in label.split(" ")[0] or label == AVG_HOURS_INSUFFICIENT_VI
