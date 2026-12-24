"""Base entities for Evohome Schedules."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EvohomeSchedulesCoordinator, ZoneSchedule


class EvohomeScheduleEntity(CoordinatorEntity[EvohomeSchedulesCoordinator]):
    """Base class for per-zone schedule entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EvohomeSchedulesCoordinator, zone_id: str) -> None:
        super().__init__(coordinator)
        self._zone_id = zone_id
        zone = coordinator.data[zone_id]
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{zone_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, zone_id)},
            name=zone.name,
            manufacturer="Honeywell / Resideo",
            model="Evohome DHW" if zone.is_dhw else "Evohome heating zone",
        )

    @property
    def zone(self) -> ZoneSchedule:
        return self.coordinator.data[self._zone_id]
