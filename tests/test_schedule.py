"""Unit tests for schedule validation and edge cases."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from custom_components.evohome_schedules.schedule import (
    ScheduleValidationError,
    daily_schedules_from_library,
    find_switchpoints,
    merge_day_schedules,
    normalize_daily_schedules,
    schedule_status,
)


def test_empty_daily_schedules_are_valid() -> None:
    assert normalize_daily_schedules({"dailySchedules": []}) == []
    assert schedule_status([]) == "empty"


def test_omitted_days_are_valid() -> None:
    payload = {
        "dailySchedules": [
            {
                "dayOfWeek": "Monday",
                "switchpoints": [
                    {"heatSetpoint": 21.0, "timeOfDay": "06:00:00"},
                    {"heatSetpoint": 15.0, "timeOfDay": "10:30:00"},
                ],
            },
            {
                "dayOfWeek": "Saturday",
                "switchpoints": [
                    {"heatSetpoint": 21.0, "timeOfDay": "08:00:00"},
                    {"heatSetpoint": 15.0, "timeOfDay": "14:30:00"},
                ],
            },
        ]
    }
    result = normalize_daily_schedules(payload)
    assert [day["dayOfWeek"] for day in result] == ["Monday", "Saturday"]
    assert schedule_status(result) == "partial"


def test_day_with_no_switchpoints_is_valid() -> None:
    result = normalize_daily_schedules([{"dayOfWeek": "Sunday", "switchpoints": []}])
    assert result[0]["switchpoints"] == []
    assert schedule_status(result) == "no_switchpoints"


def test_accepts_snake_case_and_hh_mm() -> None:
    result = normalize_daily_schedules(
        {
            "daily_schedules": [
                {
                    "day_of_week": "monday",
                    "switchpoints": [{"time_of_day": "06:30", "heat_setpoint": 21.0}],
                }
            ]
        }
    )
    assert result[0]["switchpoints"][0]["timeOfDay"] == "06:30:00"


def test_rejects_invalid_temperature() -> None:
    with pytest.raises(ScheduleValidationError, match="outside"):
        normalize_daily_schedules(
            [
                {
                    "dayOfWeek": "Monday",
                    "switchpoints": [{"timeOfDay": "06:30", "heatSetpoint": 99}],
                }
            ]
        )


def test_rejects_bad_time() -> None:
    with pytest.raises(ScheduleValidationError, match="time of day"):
        normalize_daily_schedules(
            [
                {
                    "dayOfWeek": "Monday",
                    "switchpoints": [{"timeOfDay": "25:00", "heatSetpoint": 21}],
                }
            ]
        )


def test_rejects_invalid_day() -> None:
    with pytest.raises(ScheduleValidationError, match="Invalid day"):
        normalize_daily_schedules([{"dayOfWeek": "Funday", "switchpoints": []}])


def test_merge_leaves_other_days_intact() -> None:
    current = normalize_daily_schedules(
        daily_schedules_from_library(
            [
                {
                    "day_of_week": "monday",
                    "switchpoints": [
                        {"time_of_day": "06:30:00", "heat_setpoint": 21.0}
                    ],
                },
                {
                    "day_of_week": "tuesday",
                    "switchpoints": [
                        {"time_of_day": "07:00:00", "heat_setpoint": 19.0}
                    ],
                },
            ]
        )
    )
    merged = merge_day_schedules(
        current,
        ["Tuesday"],
        [{"timeOfDay": "08:00", "heatSetpoint": 22.0}],
        is_dhw=False,
        min_temp=5.0,
        max_temp=35.0,
        resolution=0.5,
        max_switchpoints=6,
    )
    by_day = {day["dayOfWeek"]: day for day in merged}
    assert by_day["Monday"]["switchpoints"][0]["heatSetpoint"] == 21.0
    assert by_day["Tuesday"]["switchpoints"][0]["heatSetpoint"] == 22.0


def test_find_switchpoints_skips_missing_days() -> None:
    daily = normalize_daily_schedules(
        {
            "dailySchedules": [
                {
                    "dayOfWeek": "Monday",
                    "switchpoints": [{"timeOfDay": "06:00:00", "heatSetpoint": 21.0}],
                },
                {
                    "dayOfWeek": "Saturday",
                    "switchpoints": [{"timeOfDay": "08:00:00", "heatSetpoint": 18.0}],
                },
            ]
        }
    )
    # Wednesday 12:00 — current switchpoint is Monday 06:00, next is Saturday 08:00
    now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone(timedelta(hours=1)))
    this_sp, next_sp = find_switchpoints(daily, now, now.tzinfo)
    assert this_sp is not None and this_sp["heatSetpoint"] == 21.0
    assert next_sp is not None and next_sp["heatSetpoint"] == 18.0


def test_find_switchpoints_empty() -> None:
    assert find_switchpoints([], datetime.now(UTC), UTC) == (None, None)
