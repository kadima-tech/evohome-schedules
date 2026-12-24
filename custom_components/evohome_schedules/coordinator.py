"""Fetch and write Evohome weekly schedules."""

from __future__ import annotations

import asyncio
import json
import logging
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import timedelta, tzinfo
from typing import Any

from evohomeasync2 import EvohomeClient, HotWater, Zone
from evohomeasync2.exceptions import (
    ApiCallFailedError,
    AuthenticationFailedError,
    AuthRateLimitExceededError,
    BadUserCredentialsError,
    CommTaskFailedError,
    EvohomeError,
    InvalidGetScheduleError,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    COMM_TASK_TIMEOUT,
    DEFAULT_MAX_HEAT_SETPOINT,
    DEFAULT_MAX_SWITCHPOINTS,
    DEFAULT_MIN_HEAT_SETPOINT,
    DEFAULT_SETPOINT_RESOLUTION,
    DOMAIN,
    STATUS_ERROR,
)
from .schedule import (
    daily_schedules_from_library,
    daily_schedules_to_library,
    export_zone_schedule,
    find_switchpoints,
    merge_day_schedules,
    normalize_daily_schedules,
    schedule_status,
)
from .storage import TokenManager

_LOGGER = logging.getLogger(__name__)

type ScheduleChild = Zone | HotWater


@dataclass
class ZoneSchedule:
    """Cached schedule state for one heating zone or DHW controller."""

    zone_id: str
    name: str
    is_dhw: bool
    daily_schedules: list[dict[str, Any]] = field(default_factory=list)
    status: str = STATUS_ERROR
    this_switchpoint: dict[str, Any] | None = None
    next_switchpoint: dict[str, Any] | None = None
    min_temp: float = DEFAULT_MIN_HEAT_SETPOINT
    max_temp: float = DEFAULT_MAX_HEAT_SETPOINT
    resolution: float = DEFAULT_SETPOINT_RESOLUTION
    max_switchpoints: int = DEFAULT_MAX_SWITCHPOINTS
    error: str | None = None

    def as_export(self) -> dict[str, Any]:
        return export_zone_schedule(
            zone_id=self.zone_id,
            name=self.name,
            daily_schedules=self.daily_schedules,
            is_dhw=self.is_dhw,
        )


class EvohomeSchedulesCoordinator(DataUpdateCoordinator[dict[str, ZoneSchedule]]):
    """Coordinator that polls weekly schedules on a conservative interval."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: EvohomeClient,
        token_manager: TokenManager,
        location_id: str,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=update_interval,
        )
        self.client = client
        self.token_manager = token_manager
        self.location_id = location_id
        self.location_name = location_id
        self.system_id: str | None = None
        self._tzinfo: tzinfo | None = None

    def child_by_id(self, zone_id: str) -> ScheduleChild:
        """Return the library zone/DHW object for an id."""
        tcs = self._tcs()
        if zone_id in tcs.zone_by_id:
            return tcs.zone_by_id[zone_id]
        if tcs.hotwater and tcs.hotwater.id == zone_id:
            return tcs.hotwater
        raise HomeAssistantError(f"Unknown zone id: {zone_id}")

    def child_by_name(self, name: str) -> ScheduleChild | None:
        tcs = self._tcs()
        for zone in tcs.zones:
            if zone.name == name:
                return zone
        if tcs.hotwater and tcs.hotwater.name == name:
            return tcs.hotwater
        return None

    def _tcs(self) -> Any:
        location = self.client.location_by_id.get(self.location_id)
        if location is None:
            raise UpdateFailed(f"Location {self.location_id} is not available")
        tcs = location.tcs
        if tcs is None:
            raise UpdateFailed(f"Location {self.location_id} has no heating system")
        return tcs

    def _children(self) -> list[ScheduleChild]:
        tcs = self._tcs()
        children: list[ScheduleChild] = list(tcs.zones)
        if tcs.hotwater:
            children.append(tcs.hotwater)
        return children

    async def _async_setup(self) -> None:
        try:
            await self.client.setup()
        except BadUserCredentialsError as err:
            raise ConfigEntryAuthFailed("Invalid Evohome credentials") from err
        except AuthenticationFailedError as err:
            if isinstance(err, AuthRateLimitExceededError):
                raise UpdateFailed(
                    "Evohome authentication is rate-limited; retry later"
                ) from err
            raise ConfigEntryAuthFailed("Evohome authentication failed") from err
        except EvohomeError as err:
            raise UpdateFailed(f"Unable to connect to Evohome: {err}") from err

        location = self.client.location_by_id.get(self.location_id)
        if location is None and self.client.locations:
            location = self.client.locations[0]
            self.location_id = location.id
        if location is None:
            raise UpdateFailed("No Evohome locations found for this account")
        self.location_name = location.name
        self._tzinfo = location.tzinfo
        tcs = location.tcs
        self.system_id = tcs.id if tcs is not None else None

    async def _async_update_data(self) -> dict[str, ZoneSchedule]:
        previous = self.data or {}
        try:
            await self.client.setup()
        except BadUserCredentialsError as err:
            raise ConfigEntryAuthFailed("Invalid Evohome credentials") from err
        except AuthenticationFailedError as err:
            raise ConfigEntryAuthFailed("Evohome authentication failed") from err
        except EvohomeError as err:
            raise UpdateFailed(f"Unable to refresh Evohome schedules: {err}") from err

        updated: dict[str, ZoneSchedule] = {}
        errors = 0
        for child in self._children():
            try:
                updated[child.id] = await self._fetch_child(child)
            except ConfigEntryAuthFailed:
                raise
            except Exception as err:  # noqa: BLE001 - keep other zones available
                errors += 1
                _LOGGER.warning("Failed to fetch schedule for %s: %s", child.id, err)
                if child.id in previous:
                    updated[child.id] = previous[child.id]
                else:
                    updated[child.id] = self._error_zone(child, str(err))
        if errors and not any(zone.status != STATUS_ERROR for zone in updated.values()):
            raise UpdateFailed("Failed to fetch any Evohome schedules")
        return updated

    async def _fetch_child(self, child: ScheduleChild) -> ZoneSchedule:
        is_dhw = (
            isinstance(child, HotWater)
            or getattr(child, "is_dhw", False)
            or getattr(child, "type", "") == "DomesticHotWater"
        )
        try:
            raw = await child.get_schedule()
        except InvalidGetScheduleError as err:
            zone = self._base_zone(child, is_dhw)
            zone.status = schedule_status([])
            zone.error = str(err)
            zone.daily_schedules = []
            return zone
        except BadUserCredentialsError, AuthenticationFailedError:
            raise
        daily = daily_schedules_from_library(raw)
        return self._build_zone(child, is_dhw, daily)

    def _base_zone(self, child: ScheduleChild, is_dhw: bool) -> ZoneSchedule:
        min_temp = DEFAULT_MIN_HEAT_SETPOINT
        max_temp = DEFAULT_MAX_HEAT_SETPOINT
        resolution = DEFAULT_SETPOINT_RESOLUTION
        max_switchpoints = DEFAULT_MAX_SWITCHPOINTS
        if not is_dhw:
            min_temp = float(getattr(child, "min_heat_setpoint", min_temp))
            max_temp = float(getattr(child, "max_heat_setpoint", max_temp))
            caps = getattr(child, "schedule_capabilities", None) or {}
            if isinstance(caps, dict):
                resolution = float(
                    caps.get("setpoint_value_resolution", resolution) or resolution
                )
                max_switchpoints = int(
                    caps.get("max_switchpoints_per_day", max_switchpoints)
                    or max_switchpoints
                )
            else:
                resolution = float(
                    getattr(caps, "setpoint_value_resolution", resolution) or resolution
                )
        return ZoneSchedule(
            zone_id=child.id,
            name=child.name,
            is_dhw=is_dhw,
            min_temp=min_temp,
            max_temp=max_temp,
            resolution=resolution,
            max_switchpoints=max_switchpoints,
        )

    def _error_zone(self, child: ScheduleChild, message: str) -> ZoneSchedule:
        is_dhw = (
            isinstance(child, HotWater)
            or getattr(child, "is_dhw", False)
            or getattr(child, "type", "") == "DomesticHotWater"
        )
        zone = self._base_zone(child, is_dhw)
        zone.status = STATUS_ERROR
        zone.error = message
        return zone

    def _build_zone(
        self,
        child: ScheduleChild,
        is_dhw: bool,
        daily: list[dict[str, Any]],
    ) -> ZoneSchedule:
        zone = self._base_zone(child, is_dhw)
        zone.daily_schedules = daily
        zone.status = schedule_status(daily)
        zone.error = None
        now = dt_util.utcnow()
        this_sp, next_sp = find_switchpoints(daily, now, self._tzinfo)
        zone.this_switchpoint = this_sp
        zone.next_switchpoint = next_sp
        return zone

    def get_zone(self, zone_id: str) -> ZoneSchedule:
        if not self.data or zone_id not in self.data:
            raise HomeAssistantError(f"Unknown zone id: {zone_id}")
        return self.data[zone_id]

    async def async_refresh_zone(self, zone_id: str) -> ZoneSchedule:
        child = self.child_by_id(zone_id)
        zone = await self._fetch_child(child)
        data = dict(self.data or {})
        data[zone_id] = zone
        self.async_set_updated_data(data)
        return zone

    async def async_set_zone_schedule(
        self, zone_id: str, daily_schedules: list[dict[str, Any]]
    ) -> ZoneSchedule:
        """Validate is done by caller. PUT, await CommTask, refresh cache."""
        child = self.child_by_id(zone_id)
        previous = deepcopy(self.data.get(zone_id)) if self.data else None
        library_schedule = daily_schedules_to_library(daily_schedules)
        try:
            comm_task = await child.set_schedule(json.dumps(library_schedule))
            async with asyncio.timeout(COMM_TASK_TIMEOUT):
                await comm_task.wait()
        except (
            CommTaskFailedError,
            ApiCallFailedError,
            TimeoutError,
            EvohomeError,
        ) as err:
            await self._resync_after_failed_write(child, previous)
            raise HomeAssistantError(
                f"Failed to set schedule for {child.name} ({zone_id}): {err}"
            ) from err
        return await self.async_refresh_zone(zone_id)

    async def _resync_after_failed_write(
        self, child: ScheduleChild, previous: ZoneSchedule | None
    ) -> None:
        """Keep cached state honest after a failed PUT/CommTask."""
        try:
            zone = await self._fetch_child(child)
        except Exception:  # noqa: BLE001
            if previous is None:
                return
            data = dict(self.data or {})
            data[child.id] = previous
            self.async_set_updated_data(data)
            # Restore the library cache if the client mutated it before wait().
            if hasattr(child, "_schedule") and previous is not None:
                child._schedule = daily_schedules_to_library(  # type: ignore[assignment]  # noqa: SLF001
                    previous.daily_schedules
                )
            return
        data = dict(self.data or {})
        data[child.id] = zone
        self.async_set_updated_data(data)

    def normalize_for_zone(self, zone_id: str, payload: Any) -> list[dict[str, Any]]:
        zone = self.get_zone(zone_id)
        return normalize_daily_schedules(
            payload,
            is_dhw=zone.is_dhw,
            min_temp=zone.min_temp,
            max_temp=zone.max_temp,
            resolution=zone.resolution,
            max_switchpoints=zone.max_switchpoints,
        )

    def merge_days_for_zone(
        self,
        zone_id: str,
        days: list[Any],
        switchpoints: Any,
    ) -> list[dict[str, Any]]:
        zone = self.get_zone(zone_id)
        return merge_day_schedules(
            zone.daily_schedules,
            days,
            switchpoints,
            is_dhw=zone.is_dhw,
            min_temp=zone.min_temp,
            max_temp=zone.max_temp,
            resolution=zone.resolution,
            max_switchpoints=zone.max_switchpoints,
        )
