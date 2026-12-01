"""Polling coordinator for the Viomi (云米) integration.

One coordinator per device (per ``did``). Token keep-alive and recovery live on
the account-level :class:`ViomiAccount` so they run once per account, not once
per device.

The coordinator is profile-agnostic: it asks the device's profile which
``(siid, piid)`` properties to poll, which keeps the polling layer independent
of any particular device class.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryAuthFailed
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ViomiApiError, ViomiClient
from .const import DEFAULT_SCAN_INTERVAL
from .device_profile import ViomiDeviceInfo, ViomiDeviceProfile

if TYPE_CHECKING:
    from .account import ViomiAccount

_LOGGER = logging.getLogger(__name__)

_EXPIRED_MARKERS = ("登录已过期", "code='919'", "code=919", "919")


def _is_token_expired(message: str) -> bool:
    return any(marker in message for marker in _EXPIRED_MARKERS)


class ViomiCoordinator(DataUpdateCoordinator[dict[tuple[int, int], Any]]):
    """Polls the properties one device profile declares."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: ViomiClient,
        device: ViomiDeviceInfo,
        account: "ViomiAccount",
        profile: ViomiDeviceProfile,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"ha_viomi_cn_{device.did}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.client = client
        self.did = device.did
        self.account = account
        self.device = device
        self.profile = profile

    # -- convenience passthroughs (kept for entity/platform code) ------------

    @property
    def device_name(self) -> str:
        return self.device.name or self.did

    @property
    def device_model(self) -> str:
        return self.device.model

    # -- polling ------------------------------------------------------------

    async def _async_update_data(self) -> dict[tuple[int, int], Any]:
        # Cheap no-op outside the keep-alive window; runs once per account
        # no matter how many device coordinators call it.
        await self.account.async_maybe_keepalive()
        props = list(self.profile.poll_props)
        if not props:
            # A profile that declares nothing (e.g. generic without custom
            # entities) must not send an empty RPC request.
            return {}
        try:
            return await self.client.get_properties(props)
        except ViomiApiError as err:
            message = str(err)
            if _is_token_expired(message):
                # First try to ride it out with a loginRefresh; only ask the
                # user to re-authenticate when the token itself is dead.
                if await self.account.async_recover():
                    try:
                        return await self.client.get_properties(props)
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
