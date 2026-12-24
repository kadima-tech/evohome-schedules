"""Config flow, reauth, and options tests."""

from __future__ import annotations

from custom_components.evohome_schedules.const import (
    CONF_LOCATION_ID,
    CONF_SCAN_INTERVAL,
    DOMAIN,
)
from evohomeasync2.exceptions import (
    AuthConnectionFailedError,
    AuthRateLimitExceededError,
    BadUserCredentialsError,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from .conftest import setup_integration
from .fakes import LOCATION_ID, FakeEvohomeClient


async def test_user_flow_success(hass: HomeAssistant, mock_evohome: None) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "secret-password"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_USERNAME] == "user@example.com"
    assert result["data"][CONF_LOCATION_ID] == LOCATION_ID
    assert "secret-password" not in str(result.get("description_placeholders"))


async def test_user_flow_invalid_auth(hass: HomeAssistant, mock_evohome: None) -> None:
    FakeEvohomeClient.setup_error = BadUserCredentialsError("bad")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "wrong"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_auth"


async def test_user_flow_cannot_connect(
    hass: HomeAssistant, mock_evohome: None
) -> None:
    FakeEvohomeClient.setup_error = AuthConnectionFailedError("down")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "secret-password"},
    )
    assert result["errors"]["base"] == "cannot_connect"


async def test_user_flow_rate_limited(hass: HomeAssistant, mock_evohome: None) -> None:
    FakeEvohomeClient.setup_error = AuthRateLimitExceededError("429")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "user@example.com", CONF_PASSWORD: "secret-password"},
    )
    assert result["errors"]["base"] == "rate_limited"


async def test_reauth_success(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new-secret"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new-secret"


async def test_options_flow(
    hass: HomeAssistant, mock_evohome: None, mock_config_entry: MockConfigEntry
) -> None:
    await setup_integration(hass, mock_config_entry)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 45}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options[CONF_SCAN_INTERVAL] == 45
