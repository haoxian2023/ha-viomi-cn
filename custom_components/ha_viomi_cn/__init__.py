"""The Viomi Air Conditioner (云米空调) integration.

Re-implements, as a native Home Assistant integration, what used to be a
Node-RED flow: poll the Viomi cloud RPC endpoint every 30 seconds and bridge
control commands back to it, exposing climate / switch / select /
binary_sensor / sensor / button entities — previously done via MQTT
discovery, now done natively.

One config entry = one Viomi account (SMS login). The user picks which air
conditioners to import in the config flow and can add/remove devices later
via the options flow. Every selected device gets its own coordinator and its
own HA device; the account token is shared and kept alive once.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .account import ViomiAccount
from .api import ViomiClient
from .const import (
    CONF_API_URL,
    CONF_DEVICES,
    CONF_DID,
    CONF_TOKEN,
    DEFAULT_API_URL,
    DOMAIN,
)
from .coordinator import ViomiCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.BUTTON,
]

type ViomiConfigEntry = ConfigEntry[ViomiRuntimeData]


@dataclass
class ViomiRuntimeData:
    """Shared runtime state of one account entry."""

    session: aiohttp.ClientSession
    account: ViomiAccount
    # did -> coordinator, one per imported air conditioner
    coordinators: dict[str, ViomiCoordinator]
    # did -> {"name": ..., "model": ...} as selected by the user
    devices: dict[str, dict]


def _resolve_devices(entry: ConfigEntry) -> dict[str, dict]:
    """Return the selected device map, tolerating legacy single-device entries."""
    selected = entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES)
    if isinstance(selected, dict) and selected:
        return {str(did): (info or {}) for did, info in selected.items()}
    # Legacy v1/v2 single-device entry.
    if CONF_DID in entry.data:
        return {str(entry.data[CONF_DID]): {}}
    raise ConfigEntryNotReady("entry has no selected devices")


async def async_setup_entry(hass: HomeAssistant, entry: ViomiConfigEntry) -> bool:
    """Set up Viomi Air Conditioner from a config entry.

    The entry carries the account token obtained through the SMS login config
    flow (mobile + code -> token). One aiohttp session and one ViomiAccount
    are shared by every device coordinator.
    """
    session = aiohttp.ClientSession()
    account = ViomiAccount(
        hass=hass,
        session=session,
        entry=entry,
        api_url=entry.data.get(CONF_API_URL, DEFAULT_API_URL),
        token=entry.data[CONF_TOKEN],
    )
    devices = _resolve_devices(entry)

    coordinators: dict[str, ViomiCoordinator] = {}
    failed: list[str] = []
    for did, info in devices.items():
        client = ViomiClient(
            session=session,
            token=account.token,
            did=did,
            api_url=entry.data.get(CONF_API_URL, DEFAULT_API_URL),
        )
        account.register_client(client)
        coordinator = ViomiCoordinator(
            hass,
            client,
            did,
            account,
            device_name=info.get("name"),
            device_model=info.get("model"),
        )
        try:
            await coordinator.async_config_entry_first_refresh()
        except ConfigEntryNotReady as err:
            # One offline AC must not take the whole account entry down:
            # its entities will show unavailable until the cloud recovers.
            _LOGGER.warning(
                "云米设备 %s(%s) 首次刷新失败，将显示为不可用: %s",
                info.get("name", ""), did, err,
            )
            failed.append(did)
        coordinators[did] = coordinator

    if len(failed) == len(devices):
        await session.close()
        raise ConfigEntryNotReady(
            f"所有设备首次刷新失败（{', '.join(failed)}）"
        )

    entry.runtime_data = ViomiRuntimeData(
        session=session, account=account, coordinators=coordinators, devices=devices
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ViomiConfigEntry) -> None:
    """Reload the entry when the selected device set changes.

    Token renewals also bump entry.data, but they are applied hot on the
    running clients, so a reload is only needed when the device selection
    differs from what is currently running.
    """
    runtime: ViomiRuntimeData | None = getattr(entry, "runtime_data", None)
    new_devices = entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or {}
    new_keys = {str(did) for did in new_devices}
    if runtime is not None and set(runtime.coordinators) == new_keys:
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ViomiConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        runtime: ViomiRuntimeData = entry.runtime_data
        await runtime.session.close()
        entry.runtime_data = None
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ViomiConfigEntry, device_entry
) -> bool:
    """Allow removing devices that are no longer part of the selection.

    Users deselect a device via the options flow (entities disappear on
    reload); the leftover device-registry entry can then be deleted here.
    """
    selected = entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or {}
    current_dids = {str(did) for did in selected}
    for domain, ident in device_entry.identifiers:
        if domain == DOMAIN and str(ident) not in current_dids:
            return True
    return False
