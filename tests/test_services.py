"""Service, validation, and CommTask tests."""

from __future__ import annotations

import pytest
from custom_components.evohome_schedules.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant.common import MockConfigEntry

from .conftest import setup_integration
from .fakes import ZONE_KLEEDKAMER, ZONE_WOONKAMER, FakeEvohomeClient, week_schedule


async def test_get_schedule(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    response = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"zone_id": ZONE_WOONKAMER},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    assert response["zone_id"] == ZONE_WOONKAMER
    assert response["dailySchedules"]
    assert response["dailySchedules"][0]["dayOfWeek"] == "Monday"


async def test_set_schedule(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    schedule = {
        "dailySchedules": [
            {
                "dayOfWeek": "Monday",
                "switchpoints": [
                    {"timeOfDay": "07:00", "heatSetpoint": 20.0},
                    {"timeOfDay": "23:00", "heatSetpoint": 16.0},
                ],
            }
        ]
    }
    await hass.services.async_call(
        DOMAIN,
        "set_schedule",
        {"zone_id": ZONE_WOONKAMER, "schedule": schedule},
        blocking=True,
    )
    zone = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_WOONKAMER]
    assert zone.set_calls
    assert zone.set_calls[-1][0]["day_of_week"] == "monday"
    assert zone.set_calls[-1][0]["switchpoints"][0]["heat_setpoint"] == 20.0


async def test_apply_day_schedule_leaves_other_days(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    zone = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_WOONKAMER]
    original_monday = [
        point
        for day in zone._schedule
        if day["day_of_week"] == "monday"
        for point in day["switchpoints"]
    ]
    await hass.services.async_call(
        DOMAIN,
        "apply_day_schedule",
        {
            "zone_id": ZONE_WOONKAMER,
            "days": ["Tuesday"],
            "switchpoints": [
                {"timeOfDay": "08:00", "heatSetpoint": 22.0},
                {"timeOfDay": "21:00", "heatSetpoint": 17.0},
            ],
        },
        blocking=True,
    )
    written = zone.set_calls[-1]
    by_day = {day["day_of_week"]: day for day in written}
    assert by_day["monday"]["switchpoints"] == original_monday
    assert by_day["tuesday"]["switchpoints"][0]["heat_setpoint"] == 22.0
    assert "wednesday" in by_day


async def test_copy_zone_schedule(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    await hass.services.async_call(
        DOMAIN,
        "copy_zone_schedule",
        {
            "source_zone_id": ZONE_WOONKAMER,
            "target_zone_ids": [ZONE_KLEEDKAMER],
        },
        blocking=True,
    )
    source = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_WOONKAMER]
    target = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_KLEEDKAMER]
    assert target._schedule == source._schedule


async def test_export_import_round_trip_by_id(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    exported = await hass.services.async_call(
        DOMAIN,
        "export_schedules",
        {},
        blocking=True,
        return_response=True,
    )
    assert exported is not None
    # Mutate a zone, then restore
    await hass.services.async_call(
        DOMAIN,
        "set_schedule",
        {
            "zone_id": ZONE_WOONKAMER,
            "schedule": {
                "dailySchedules": [
                    {
                        "dayOfWeek": "Monday",
                        "switchpoints": [{"timeOfDay": "09:00", "heatSetpoint": 18.0}],
                    }
                ]
            },
        },
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "import_schedules",
        {"schedules": exported["schedules"], "match_by": "id"},
        blocking=True,
    )
    zone = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_WOONKAMER]
    assert len(zone._schedule) == 7


async def test_import_by_name(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    exported = await hass.services.async_call(
        DOMAIN, "export_schedules", {}, blocking=True, return_response=True
    )
    assert exported is not None
    # Drop IDs so matching must use names
    named = []
    for item in exported["schedules"]:
        copy = dict(item)
        copy.pop("zoneId", None)
        named.append(copy)
    result = await hass.services.async_call(
        DOMAIN,
        "import_schedules",
        {"schedules": named, "match_by": "name"},
        blocking=True,
        return_response=True,
    )
    assert result is not None
    assert ZONE_WOONKAMER in result["restored"]


async def test_set_schedule_validation_errors(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    with pytest.raises((ServiceValidationError, HomeAssistantError)):
        await hass.services.async_call(
            DOMAIN,
            "set_schedule",
            {
                "zone_id": ZONE_WOONKAMER,
                "schedule": {
                    "dailySchedules": [
                        {
                            "dayOfWeek": "Monday",
                            "switchpoints": [
                                {"timeOfDay": "06:30", "heatSetpoint": 99}
                            ],
                        }
                    ]
                },
            },
            blocking=True,
        )
    with pytest.raises((ServiceValidationError, HomeAssistantError)):
        await hass.services.async_call(
            DOMAIN,
            "set_schedule",
            {
                "zone_id": ZONE_WOONKAMER,
                "schedule": {
                    "dailySchedules": [
                        {
                            "dayOfWeek": "Monday",
                            "switchpoints": [{"timeOfDay": "nope", "heatSetpoint": 21}],
                        }
                    ]
                },
            },
            blocking=True,
        )
    with pytest.raises((ServiceValidationError, HomeAssistantError)):
        await hass.services.async_call(
            DOMAIN,
            "set_schedule",
            {
                "zone_id": ZONE_WOONKAMER,
                "schedule": {
                    "dailySchedules": [{"dayOfWeek": "Funday", "switchpoints": []}]
                },
            },
            blocking=True,
        )


async def test_empty_and_partial_schedules_do_not_crash(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    zone = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_WOONKAMER]
    zone._schedule = []
    await setup_integration(hass, mock_config_entry)
    response = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"zone_id": ZONE_WOONKAMER},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    assert response["dailySchedules"] == []
    assert response["status"] == "empty"

    zone._schedule = [
        {
            "day_of_week": "monday",
            "switchpoints": [{"time_of_day": "06:00:00", "heat_setpoint": 21.0}],
        },
        {
            "day_of_week": "saturday",
            "switchpoints": [{"time_of_day": "08:00:00", "heat_setpoint": 18.0}],
        },
    ]
    await hass.services.async_call(DOMAIN, "refresh_schedules", {}, blocking=True)
    response = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"zone_id": ZONE_WOONKAMER},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    assert response["status"] == "partial"


async def test_comm_task_failure_does_not_clobber_cache(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    zone = FakeEvohomeClient.shared_location.tcs.zone_by_id[ZONE_WOONKAMER]
    before = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"zone_id": ZONE_WOONKAMER},
        blocking=True,
        return_response=True,
    )
    zone.fail_next_set = True
    # After a failed wait, GET still returns whatever the fake stored.
    # Make GET restore the previous week so cache stays original.
    original = week_schedule()

    async def failing_set(schedule):  # type: ignore[no-untyped-def]
        zone.set_calls.append(schedule)
        zone._schedule = original
        from .fakes import FakeCommTask

        return FakeCommTask(fail=True)

    zone.set_schedule = failing_set  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "set_schedule",
            {
                "zone_id": ZONE_WOONKAMER,
                "schedule": {
                    "dailySchedules": [
                        {
                            "dayOfWeek": "Monday",
                            "switchpoints": [
                                {"timeOfDay": "09:00", "heatSetpoint": 18.0}
                            ],
                        }
                    ]
                },
            },
            blocking=True,
        )
    after = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"zone_id": ZONE_WOONKAMER},
        blocking=True,
        return_response=True,
    )
    assert before is not None and after is not None
    assert after["dailySchedules"] == before["dailySchedules"]


async def test_target_schedule_sensor_entity(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    entity_id = next(
        state.entity_id
        for state in hass.states.async_all("sensor")
        if state.attributes.get("zone_id") == ZONE_WOONKAMER
    )
    response = await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"entity_id": entity_id},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    assert response["zone_id"] == ZONE_WOONKAMER
