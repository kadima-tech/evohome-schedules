"""Config flow for Evohome Schedules."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from evohomeasync2 import EvohomeClient
from evohomeasync2.exceptions import (
    AuthConnectionFailedError,
    AuthenticationFailedError,
    AuthRateLimitExceededError,
    BadUserCredentialsError,
    EvohomeError,
)
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_LOCATION_ID,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    MAX_SCAN_INTERVAL_MINUTES,
    MIN_SCAN_INTERVAL_MINUTES,
)
from .storage import TokenManager

STEP_USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_USERNAME): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        probatio.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(
                type=TextSelectorType.PASSWORD, autocomplete="current-password"
            )
        ),
    }
)

STEP_REAUTH_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(
                type=TextSelectorType.PASSWORD, autocomplete="current-password"
            )
        ),
    }
)


async def _async_list_locations(
    hass: Any, username: str, password: str
) -> list[tuple[str, str]]:
    """Authenticate and return (location_id, name) pairs."""
    token_manager = TokenManager(
        hass, username, password, async_get_clientsession(hass)
    )
    client = EvohomeClient(token_manager)
    await client.setup()
    await token_manager.save_access_token()
    locations: list[tuple[str, str]] = []
    for location in client.locations:
        if location.tcs is None:
            continue
        locations.append((location.id, location.name))
    if not locations:
        raise EvohomeError("No Evohome heating systems found on this account")
    return locations


class EvohomeSchedulesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Evohome Schedules."""

    VERSION = 1

    def __init__(self) -> None:
        self._username: str | None = None
        self._password: str | None = None
        self._locations: list[tuple[str, str]] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            username = str(user_input[CONF_USERNAME]).strip()
            password = str(user_input[CONF_PASSWORD])
            try:
                locations = await _async_list_locations(self.hass, username, password)
            except BadUserCredentialsError:
                errors["base"] = "invalid_auth"
            except AuthRateLimitExceededError:
                errors["base"] = "rate_limited"
            except AuthConnectionFailedError, AuthenticationFailedError:
                errors["base"] = "cannot_connect"
            except EvohomeError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(username.lower())
                self._abort_if_unique_id_configured()
                self._username = username
                self._password = password
                self._locations = locations
                if len(locations) == 1:
                    return self._create_entry(locations[0][0], locations[0][1])
                return await self.async_step_location()

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            location_id = user_input[CONF_LOCATION_ID]
            name = next(
                (label for loc_id, label in self._locations if loc_id == location_id),
                location_id,
            )
            return self._create_entry(location_id, name)

        options = {loc_id: name for loc_id, name in self._locations}
        return self.async_show_form(
            step_id="location",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_LOCATION_ID): probatio.In(options)}
            ),
        )

    def _create_entry(self, location_id: str, location_name: str) -> ConfigFlowResult:
        assert self._username is not None
        assert self._password is not None
        return self.async_create_entry(
            title=f"Evohome Schedules ({location_name})",
            data={
                CONF_USERNAME: self._username,
                CONF_PASSWORD: self._password,
                CONF_LOCATION_ID: location_id,
            },
            options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL_MINUTES},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        username = entry.data[CONF_USERNAME]
        if user_input is not None:
            password = str(user_input[CONF_PASSWORD])
            try:
                await _async_list_locations(self.hass, username, password)
            except BadUserCredentialsError:
                errors["base"] = "invalid_auth"
            except AuthRateLimitExceededError:
                errors["base"] = "rate_limited"
            except AuthConnectionFailedError, AuthenticationFailedError, EvohomeError:
                errors["base"] = "cannot_connect"
            else:
                token_manager = TokenManager(
                    self.hass,
                    username,
                    password,
                    async_get_clientsession(self.hass),
                )
                await token_manager.async_clear_cache()
                # Re-login so the new password's tokens are cached before reload.
                await _async_list_locations(self.hass, username, password)
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: password}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_SCHEMA,
            errors=errors,
            description_placeholders={"username": username},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> EvohomeSchedulesOptionsFlow:
        return EvohomeSchedulesOptionsFlow()


class EvohomeSchedulesOptionsFlow(OptionsFlowWithReload):
    """Handle scan-interval options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES
        )
        schema = probatio.Schema(
            {
                probatio.Required(CONF_SCAN_INTERVAL, default=current): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL_MINUTES,
                        max=MAX_SCAN_INTERVAL_MINUTES,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
