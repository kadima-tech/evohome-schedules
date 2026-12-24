"""Manual refresh buttons for Evohome schedules."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EvohomeSchedulesConfigEntry
from .coordinator import EvohomeSchedulesCoordinator
from .entity import EvohomeScheduleEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvohomeSchedulesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a refresh button per zone plus a location-wide refresh."""
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = [EvohomeRefreshAllButton(coordinator)]
    entities.extend(
        EvohomeRefreshZoneButton(coordinator, zone_id) for zone_id in coordinator.data
    )
    async_add_entities(entities)


class EvohomeRefreshAllButton(ButtonEntity):
    """Force an immediate refresh of every zone schedule."""

    _attr_has_entity_name = True
    _attr_translation_key = "refresh_schedules"
    _attr_should_poll = False

    def __init__(self, coordinator: EvohomeSchedulesCoordinator) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_refresh"
        first = next(iter(coordinator.data.values()), None)
        if first is not None:
            from homeassistant.helpers.device_registry import DeviceInfo

            from .const import DOMAIN

            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, coordinator.location_id)},
            )

    async def async_press(self) -> None:
        await self.coordinator.async_refresh()


class EvohomeRefreshZoneButton(EvohomeScheduleEntity, ButtonEntity):
    """Force an immediate refresh of one zone schedule."""

    _attr_translation_key = "refresh_zone_schedule"

    def __init__(self, coordinator: EvohomeSchedulesCoordinator, zone_id: str) -> None:
        super().__init__(coordinator, zone_id)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{zone_id}_refresh"

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        return {"zone_id": self._zone_id}

    async def async_press(self) -> None:
        await self.coordinator.async_refresh_zone(self._zone_id)
