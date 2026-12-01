"""Polling coordinator for the Viomi Air Conditioner integration.

One coordinator per device (per ``did``). Token keep-alive and recovery live
on the account-level :class:`ViomiAccount` so they run once per account, not
once per device.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryAuthFailed
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ViomiApiError, ViomiClient
from .const import (
    ALL_PROPS,
    DEFAULT_MODEL,
    DEFAULT_NAME,
    DEFAULT_SCAN_INTERVAL,
)

if TYPE_CHECKING:
    from .account import ViomiAccount

_LOGGER = logging.getLogger(__name__)

_EXPIRED_MARKERS = ("登录已过期", "code='919'", "code=919", "919")


def _is_token_expired(message: str) -> bool:
    return any(marker in message for marker in _EXPIRED_MARKERS)


class ViomiCoordinator(DataUpdateCoordinator[dict[tuple[int, int], Any]]):
    """Polls every (siid, piid) property of one air conditioner.

    Mirrors the original flow's 30-second inject-node cadence
    (15s interval, doubled by an extra one-off inject chained on start).
    """

    def __init__(
        self,
        hass: HomeAssistant,
        client: ViomiClient,
        did: str,
        account: "ViomiAccount",
        device_name: str | None = None,
        device_model: str | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"ha_viomi_cn_{did}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.client = client
        self.did = did
        self.account = account
        self.device_name = device_name or DEFAULT_NAME
        self.device_model = device_model or DEFAULT_MODEL

    # -- polling ------------------------------------------------------------

    async def _async_update_data(self) -> dict[tuple[int, int], Any]:
        # Cheap no-op outside the keep-alive window; runs once per account
        # no matter how many device coordinators call it.
        await self.account.async_maybe_keepalive()
        try:
            return await self.client.get_properties(ALL_PROPS)
        except ViomiApiError as err:
            message = str(err)
            if _is_token_expired(message):
                # First try to ride it out with a loginRefresh; only ask the
                # user to re-authenticate when the token itself is dead.
                if await self.account.async_recover():
                    try:
                        return await self.client.get_properties(ALL_PROPS)
                    except ViomiApiError as retry_err:
                        raise UpdateFailed(str(retry_err)) from retry_err
                raise ConfigEntryAuthFailed(message) from err
            raise UpdateFailed(message) from err

    async def async_set_properties(self, values: dict[tuple[int, int], Any]) -> None:
        """Push property changes to the device, then optimistically update local state.

        Optimistic update makes entities reflect the change immediately instead
        of waiting up to 30s for the next poll, same as the original flow felt
        (each control node produced instant local switch/select feedback).
        """
        await self.client.set_properties(values)
        merged = {**(self.data or {}), **values}
        self.async_set_updated_data(merged)
