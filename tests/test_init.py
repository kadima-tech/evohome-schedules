"""Setup, token persistence, and coexistence tests."""

from __future__ import annotations

from custom_components.evohome_schedules.const import DOMAIN, EVOHOME_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from .conftest import setup_integration
from .fakes import PASSWORD_LOGINS, ZONE_WOONKAMER


async def test_setup_creates_schedule_sensor(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    states = [
        state
        for state in hass.states.async_all("sensor")
        if state.attributes.get("zone_id") == ZONE_WOONKAMER
    ]
    assert states
    assert states[0].attributes["dailySchedules"]
    assert DOMAIN == "evohome_schedules"
    assert DOMAIN != EVOHOME_DOMAIN


async def test_token_persistence_avoids_second_password_login(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    first_logins = len(PASSWORD_LOGINS)
    assert first_logins >= 1

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    PASSWORD_LOGINS.clear()
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert PASSWORD_LOGINS == []


async def test_unload(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_does_not_register_evohome_domain(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    assert hass.services.has_service(DOMAIN, "get_schedule")
    assert not hass.services.has_service(EVOHOME_DOMAIN, "get_schedule")
    climate = [
        state.entity_id
        for state in hass.states.async_all("climate")
        if state.entity_id.startswith("climate.")
    ]
    assert climate == []
