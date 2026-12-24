"""Fake evohome-async objects for tests (no HTTP, no credentials)."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from evohomeasync2.exceptions import (
    CommTaskFailedError,
)

# Placeholder IDs for tests only.
ZONE_WOONKAMER = "1000001"
ZONE_KLEEDKAMER = "1000002"
ZONE_ZOLDER = "1000003"
LOCATION_ID = "location-1"
SYSTEM_ID = "1000000"


def week_schedule(
    temp_day: float = 21.0, temp_night: float = 15.0
) -> list[dict[str, Any]]:
    days = [
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    ]
    return [
        {
            "day_of_week": day,
            "switchpoints": [
                {"time_of_day": "06:30:00", "heat_setpoint": temp_day},
                {"time_of_day": "22:30:00", "heat_setpoint": temp_night},
            ],
        }
        for day in days
    ]


class FakeCommTask:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.waited = False

    async def wait(self, *, interval: float = 0.5) -> None:
        self.waited = True
        if self.fail:
            raise CommTaskFailedError("CommTask failed")


class FakeZone:
    def __init__(
        self,
        zone_id: str,
        name: str,
        schedule: list[dict[str, Any]] | None = None,
        *,
        is_dhw: bool = False,
    ) -> None:
        self.id = zone_id
        self.name = name
        self.is_dhw = is_dhw
        self.type = "DomesticHotWater" if is_dhw else "HeatingZone"
        self._schedule = deepcopy(schedule if schedule is not None else week_schedule())
        self.min_heat_setpoint = 5.0
        self.max_heat_setpoint = 35.0
        self.schedule_capabilities = {
            "max_switchpoints_per_day": 6,
            "setpoint_value_resolution": 0.5,
        }
        self.set_calls: list[list[dict[str, Any]]] = []
        self.fail_next_set = False
        self.get_error: Exception | None = None

    async def get_schedule(self) -> list[dict[str, Any]]:
        if self.get_error:
            raise self.get_error
        return deepcopy(self._schedule)

    async def set_schedule(self, schedule: list[dict[str, Any]] | str) -> FakeCommTask:
        payload = (
            json.loads(schedule) if isinstance(schedule, str) else deepcopy(schedule)
        )
        if not isinstance(payload, list):
            raise TypeError("expected list schedule")
        self.set_calls.append(deepcopy(payload))
        # Library mutates cache before CommTask completes.
        self._schedule = deepcopy(payload)
        return FakeCommTask(fail=self.fail_next_set)


class FakeTcs:
    def __init__(self, zones: list[FakeZone], hotwater: FakeZone | None = None) -> None:
        self.id = SYSTEM_ID
        self.zones = zones
        self.zone_by_id = {zone.id: zone for zone in zones}
        self.hotwater = hotwater

    @property
    def zone_by_name(self) -> dict[str, FakeZone]:
        return {zone.name: zone for zone in self.zones}


class FakeLocation:
    def __init__(self, tcs: FakeTcs) -> None:
        self.id = LOCATION_ID
        self.name = "Home"
        self.tcs = tcs
        self.tzinfo = timezone(timedelta(hours=1))


class FakeEvohomeClient:
    """Stand-in for evohomeasync2.EvohomeClient."""

    setup_error: Exception | None = None
    instances: list[FakeEvohomeClient] = []
    shared_location: FakeLocation | None = None

    def __init__(self, token_manager: Any, *args: Any, **kwargs: Any) -> None:
        self.token_manager = token_manager
        if FakeEvohomeClient.shared_location is None:
            FakeEvohomeClient.shared_location = default_location()
        self._location = FakeEvohomeClient.shared_location
        self._setup_done = False
        FakeEvohomeClient.instances.append(self)

    @property
    def locations(self) -> list[FakeLocation]:
        return [self._location]

    @property
    def location_by_id(self) -> dict[str, FakeLocation]:
        return {self._location.id: self._location}

    async def setup(self) -> None:
        if FakeEvohomeClient.setup_error is not None:
            raise FakeEvohomeClient.setup_error
        await self.token_manager.get_access_token()
        self._setup_done = True


def default_location(*, with_dhw: bool = False) -> FakeLocation:
    zones = [
        FakeZone(ZONE_WOONKAMER, "Living Room"),
        FakeZone(ZONE_KLEEDKAMER, "Bedroom", week_schedule(20.0, 16.0)),
        FakeZone(ZONE_ZOLDER, "Attic"),
    ]
    dhw = FakeZone("dhw-1", "Domestic Hot Water", is_dhw=True) if with_dhw else None
    if dhw:
        dhw._schedule = [
            {
                "day_of_week": "monday",
                "switchpoints": [
                    {"time_of_day": "06:30:00", "dhw_state": "on"},
                    {"time_of_day": "22:30:00", "dhw_state": "off"},
                ],
            }
        ]
    return FakeLocation(FakeTcs(zones, dhw))


def reset_fakes() -> None:
    FakeEvohomeClient.setup_error = None
    FakeEvohomeClient.instances = []
    FakeEvohomeClient.shared_location = default_location()


PASSWORD_LOGINS: list[str] = []


async def fake_fetch_access_token(self: Any) -> None:
    """Count password logins; never records the password."""
    PASSWORD_LOGINS.append("login")
    self._access_token = "access-token"
    self._access_token_expires = datetime.now(UTC) + timedelta(hours=1)
    self._refresh_token = "refresh-token"
    self._was_authenticated = True
