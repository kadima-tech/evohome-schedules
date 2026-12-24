"""Shared fixtures for Evohome Schedules tests."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import patch

import pytest
from custom_components.evohome_schedules.const import (
    CONF_LOCATION_ID,
    CONF_SCAN_INTERVAL,
    DOMAIN,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from .fakes import (
    LOCATION_ID,
    PASSWORD_LOGINS,
    FakeEvohomeClient,
    fake_fetch_access_token,
    reset_fakes,
)

pytest_plugins = ["pytest_homeassistant"]


@pytest.fixture(autouse=True)
def _reset() -> Generator[None]:
    reset_fakes()
    PASSWORD_LOGINS.clear()
    yield
    reset_fakes()
    PASSWORD_LOGINS.clear()


@pytest.fixture
def mock_evohome() -> Generator[None]:
    with (
        patch(
            "custom_components.evohome_schedules.config_flow.EvohomeClient",
            FakeEvohomeClient,
        ),
        patch(
            "custom_components.evohome_schedules.EvohomeClient",
            FakeEvohomeClient,
        ),
        patch(
            "custom_components.evohome_schedules.storage.TokenManager.fetch_access_token",
            fake_fetch_access_token,
        ),
    ):
        yield


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="user@example.com",
        title="Evohome Schedules (Home)",
        data={
            CONF_USERNAME: "user@example.com",
            CONF_PASSWORD: "secret-password",
            CONF_LOCATION_ID: LOCATION_ID,
        },
        options={CONF_SCAN_INTERVAL: 30},
    )


async def setup_integration(
    hass: HomeAssistant, entry: MockConfigEntry
) -> MockConfigEntry:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
