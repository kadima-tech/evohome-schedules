"""Persist evohome-async OAuth tokens in Home Assistant .storage."""

from __future__ import annotations

from typing import Any, NotRequired, TypedDict, override

from evohomeasync2.auth import AbstractTokenManager
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_VERSION


class _TokenStoreT(TypedDict):
    username: str
    refresh_token: str
    access_token: str
    access_token_expires: str
    session_id: NotRequired[str]


def storage_key_for_username(username: str) -> str:
    """Return a per-account Store key that cannot collide with built-in evohome."""
    safe = "".join(ch if ch.isalnum() else "_" for ch in username.strip().lower())
    return f"{DOMAIN}.{safe}"


class TokenManager(AbstractTokenManager):
    """Token manager that caches OAuth tokens in Home Assistant's Store.

    Honeywell/Resideo rate-limit password logins, not authenticated API calls
    or refresh-token grants. Loading a cached access/refresh token on startup
    avoids repeated password authentication.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        username: str,
        password: str,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(username, password, *args, **kwargs)
        self._store: Store[_TokenStoreT] = Store(
            hass, STORAGE_VERSION, storage_key_for_username(username)
        )
        self._store_initialized = False

    @override
    async def get_access_token(self) -> str:
        """Return a valid access token, loading the cache on first use."""
        if not self._store_initialized:
            await self._load_cache_from_store()
        return await super().get_access_token()

    async def _load_cache_from_store(self) -> None:
        cache = await self._store.async_load()
        self._store_initialized = True
        if not cache or cache.get("username") != self.client_id:
            return
        if cache.get("access_token") and cache.get("refresh_token"):
            self.import_access_token(
                {
                    "access_token": cache["access_token"],
                    "access_token_expires": cache["access_token_expires"],
                    "refresh_token": cache["refresh_token"],
                }
            )

    @override
    async def save_access_token(self) -> None:
        """Save the access token, expiry, and refresh token. Never logs secrets."""
        cache: _TokenStoreT = {
            "username": self.client_id,
            **self.export_access_token(),
        }
        await self._store.async_save(cache)

    async def async_clear_cache(self) -> None:
        """Drop cached tokens after credentials change."""
        self.clear_access_token()
        self._refresh_token = ""
        await self._store.async_remove()
        self._store_initialized = True
