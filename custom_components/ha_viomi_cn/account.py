"""Account-level token management for the Viomi Air Conditioner integration.

One Viomi account = one config entry. The token is shared by every device
coordinator under that entry, so keep-alive and recovery happen once here and
are fanned out to all clients. Renewed tokens are persisted back into the
config entry so they survive HA restarts.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .api import ViomiApiError, ViomiAuthError, async_login_with_password, async_refresh_login
from .const import (
    CONF_MOBILE,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USER_ID,
    TOKEN_KEEPALIVE_INTERVAL,
)

if TYPE_CHECKING:
    from .api import ViomiClient

_LOGGER = logging.getLogger(__name__)


@dataclass
class ViomiAccount:
    """Owns the account token and keeps it alive for all device clients."""

    hass: HomeAssistant
    session: aiohttp.ClientSession
    entry: ConfigEntry
    api_url: str
    token: str

    _clients: list["ViomiClient"] = field(default_factory=list, init=False)
    _last_keepalive: float = field(default=0.0, init=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    def register_client(self, client: "ViomiClient") -> None:
        """Attach a device client that follows this account's token."""
        client.set_token(self.token)
        self._clients.append(client)

    # -- keep-alive ----------------------------------------------------------

    async def async_maybe_keepalive(self) -> None:
        """Called from any coordinator poll; deduplicated by monotonic time.

        Not fatal on failure: the RPC token may still work, and the next
        expired-RPC error will route through :meth:`async_recover`.
        """
        now = time.monotonic()
        if now - self._last_keepalive < TOKEN_KEEPALIVE_INTERVAL:
            return
        async with self._lock:
            if time.monotonic() - self._last_keepalive < TOKEN_KEEPALIVE_INTERVAL:
                return  # another poll won the race while we waited
            try:
                await self._async_refresh_and_apply()
            except (ViomiAuthError, ViomiApiError) as err:
                _LOGGER.warning("Viomi token keep-alive failed: %s", err)
                return
            self._last_keepalive = time.monotonic()

    async def async_recover(self) -> bool:
        """Recover from an expired-token RPC error.

        Two-stage self-healing: first try ``loginRefresh`` (token renewal);
        if the token itself is dead, transparently re-login with the stored
        account password. The user only ever sees a re-auth prompt when both
        stages fail (e.g. the password was changed in the app).
        """
        async with self._lock:
            try:
                await self._async_refresh_and_apply()
            except (ViomiAuthError, ViomiApiError):
                _LOGGER.info("Viomi loginRefresh did not recover the token, trying password re-login")
                if not await self._async_relogin():
                    return False
            self._last_keepalive = time.monotonic()
            _LOGGER.info("Viomi token recovered")
            return True

    async def _async_relogin(self) -> bool:
        """Re-login with the stored credentials and fan out the new token."""
        mobile = self.entry.data.get(CONF_MOBILE)
        password = self.entry.data.get(CONF_PASSWORD)
        if not mobile or not password:
            return False
        try:
            info = await async_login_with_password(self.session, mobile, password)
        except (ViomiAuthError, ViomiApiError) as err:
            _LOGGER.warning("Viomi password re-login failed: %s", err)
            return False
        new_token = info["token"]
        self.token = new_token
        for client in self._clients:
            client.set_token(new_token)
        self.hass.config_entries.async_update_entry(
            self.entry,
            data={
                **self.entry.data,
                CONF_TOKEN: new_token,
                CONF_USER_ID: info.get("user_id") or self.entry.data.get(CONF_USER_ID, ""),
            },
        )
        return True

    async def _async_refresh_and_apply(self) -> None:
        """Refresh the token and fan it out to every registered client."""
        info = await async_refresh_login(self.session, self.token)
        new_token = info.get("token") or self.token
        if new_token != self.token:
            _LOGGER.info("Viomi token renewed, persisting to config entry")
            self.token = new_token
            for client in self._clients:
                client.set_token(new_token)
            # Persisting triggers the update listener, which reloads the
            # entry only when the selected device set changed (see __init__).
            self.hass.config_entries.async_update_entry(
                self.entry, data={**self.entry.data, CONF_TOKEN: new_token}
            )
