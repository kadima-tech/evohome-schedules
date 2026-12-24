"""Evohome Schedules: weekly heating schedule companion for Home Assistant."""

from __future__ import annotations

from datetime import timedelta

from evohomeasync2 import EvohomeClient
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_LOCATION_ID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
)
from .coordinator import EvohomeSchedulesCoordinator
from .services import async_setup_services
from .storage import TokenManager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BUTTON]

type EvohomeSchedulesConfigEntry = ConfigEntry[EvohomeSchedulesCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register schedule actions even before a config entry is loaded."""
    async_setup_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: EvohomeSchedulesConfigEntry
) -> bool:
    """Set up Evohome Schedules from a config entry."""
    token_manager = TokenManager(
        hass,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        async_get_clientsession(hass),
    )
    client = EvohomeClient(token_manager)
    minutes = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES))
    coordinator = EvohomeSchedulesCoordinator(
        hass,
        entry,
        client,
        token_manager,
        location_id=str(entry.data[CONF_LOCATION_ID]),
        update_interval=timedelta(minutes=minutes),
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: EvohomeSchedulesConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
