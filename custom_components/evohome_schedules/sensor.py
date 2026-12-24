"""Per-zone weekly schedule sensors."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EvohomeSchedulesConfigEntry
from .const import DOMAIN
from .coordinator import EvohomeSchedulesCoordinator
from .entity import EvohomeScheduleEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvohomeSchedulesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up schedule sensors for every zone (and DHW, if present)."""
    coordinator = entry.runtime_data
    # Hub device so zone devices can reference a parent without touching evohome.
    hub = DeviceInfo(
        identifiers={(DOMAIN, coordinator.location_id)},
        name=coordinator.location_name,
        manufacturer="Honeywell / Resideo",
        model="Evohome location",
    )
    entities: list[SensorEntity] = [EvohomeScheduleHubSensor(coordinator, hub)]
    entities.extend(
        EvohomeZoneScheduleSensor(coordinator, zone_id) for zone_id in coordinator.data
    )
    async_add_entities(entities)


class EvohomeScheduleHubSensor(SensorEntity):
    """Location-level schedule status sensor."""

    _attr_has_entity_name = True
    _attr_translation_key = "schedule_hub"
    _attr_should_poll = False

    def __init__(
        self, coordinator: EvohomeSchedulesCoordinator, device_info: DeviceInfo
    ) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_hub"
        self._attr_device_info = device_info

    @property
    def native_value(self) -> str:
        zones = self.coordinator.data or {}
        return str(len(zones))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        zones = self.coordinator.data or {}
        return {
            "location_id": self.coordinator.location_id,
            "system_id": self.coordinator.system_id,
            "zones": {
                zone.zone_id: {"name": zone.name, "status": zone.status}
                for zone in zones.values()
            },
        }

    async def async_update(self) -> None:
        await self.coordinator.async_request_refresh()


class EvohomeZoneScheduleSensor(EvohomeScheduleEntity, SensorEntity):
    """Weekly schedule for one zone, with next setpoint as state."""

    _attr_translation_key = "zone_schedule"

    def __init__(self, coordinator: EvohomeSchedulesCoordinator, zone_id: str) -> None:
        super().__init__(coordinator, zone_id)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{zone_id}_schedule"
        if not coordinator.data[zone_id].is_dhw:
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float | str | None:
        zone = self.zone
        nxt = zone.next_switchpoint
        if nxt is None:
            return zone.status
        if zone.is_dhw:
            return str(nxt.get("dhwState", zone.status))
        if "heatSetpoint" in nxt:
            return float(nxt["heatSetpoint"])
        return zone.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        zone = self.zone
        return {
            "zone_id": zone.zone_id,
            "zone_name": zone.name,
            "is_dhw": zone.is_dhw,
            "status": zone.status,
            "error": zone.error,
            "this_switchpoint": zone.this_switchpoint,
            "next_switchpoint": zone.next_switchpoint,
            "dailySchedules": zone.daily_schedules,
            "min_heat_setpoint": None if zone.is_dhw else zone.min_temp,
            "max_heat_setpoint": None if zone.is_dhw else zone.max_temp,
        }
