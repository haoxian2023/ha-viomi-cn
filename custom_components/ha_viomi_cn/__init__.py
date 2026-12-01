"""The Viomi (云米) integration for Home Assistant.

Bridges Viomi cloud devices onto the local dashboard. One config entry = one
Viomi account; every selected device gets its own coordinator and its own HA
device, while the account token is shared and kept alive once.

Architecture
------------
``device_profile``
    Registry of *device profiles*. A profile declares what a class of device
    exposes (climate spec, sensors, switches, ...). New device types are added
    by dropping a module into ``devices/``.
``entity_descriptions``
    Frozen descriptions shared by profiles and by user-defined custom entities.
``devices/``
    One module per built-in device profile (``air_conditioner``), plus the
    ``generic`` fallback used for custom entities.
``coordinator``
    Profile-agnostic polling: it asks the profile which properties to fetch.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .account import ViomiAccount
from .api import ViomiClient
from .const import (
    CONF_API_URL,
    CONF_CUSTOM_ENTITIES,
    CONF_DEVICES,
    CONF_DID,
    CONF_TOKEN,
    DEFAULT_API_URL,
    DOMAIN,
)
from .coordinator import ViomiCoordinator
from .device_profile import ViomiDeviceInfo, resolve_profile
from .entity_descriptions import description_from_custom

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.BUTTON,
]

@dataclass
class ViomiRuntimeData:
    """Shared runtime state of one account entry."""

    session: aiohttp.ClientSession
    account: ViomiAccount
    # did -> coordinator, one per imported device
    coordinators: dict[str, ViomiCoordinator]
    # did -> {"name": ..., "model": ..., ...} as selected by the user
    devices: dict[str, dict]


# Declared after the dataclass so the type parameter is defined.
ViomiConfigEntry = ConfigEntry[ViomiRuntimeData]


def _resolve_devices(entry: ConfigEntry) -> dict[str, dict]:
    """Return the selected device map, tolerating legacy single-device entries."""
    selected = entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES)
    if isinstance(selected, dict) and selected:
        return {str(did): (info or {}) for did, info in selected.items()}
    # Legacy v1/v2 single-device entry.
    if CONF_DID in entry.data:
        return {str(entry.data[CONF_DID]): {}}
    raise ConfigEntryNotReady("entry has no selected devices")


def _custom_entities(entry: ConfigEntry) -> dict[str, list[dict]]:
    """User-declared entities, keyed by did."""
    raw = entry.options.get(CONF_CUSTOM_ENTITIES) or {}
    if not isinstance(raw, dict):
        _LOGGER.warning("自定义实体配置格式无效，已忽略: %r", type(raw))
        return {}
    return {str(did): list(items) for did, items in raw.items() if isinstance(items, list)}


def _build_profile(device: ViomiDeviceInfo, custom: list[dict]):
    """Resolve the device's profile and inject any user-defined entities."""
    profile = resolve_profile(device)

    parsed: dict[str, list] = {}
    for index, raw in enumerate(custom):
        try:
            platform, description = description_from_custom(raw, index)
        except (ValueError, TypeError) as err:
            _LOGGER.warning(
                "设备 %s 的自定义实体配置无效，已跳过: %s", device.did, err
            )
            continue
        parsed.setdefault(platform, []).append(description)

    if parsed:
        setter = getattr(profile, "set_custom_entities", None)
        if setter is None:
            # Built-in profiles own their entity set; custom entities would
            # otherwise collide with the profile's own unique_ids.
            _LOGGER.warning(
                "设备 %s 使用内置组件 %s，自定义实体不会生效（仅通用设备支持）",
                device.did,
                profile.device_type,
            )
        else:
            for platform, descriptions in parsed.items():
                setter(platform, descriptions)

    return profile


async def async_setup_entry(hass: HomeAssistant, entry: ViomiConfigEntry) -> bool:
    """Set up the Viomi integration from a config entry."""
    session = aiohttp.ClientSession()
    account = ViomiAccount(
        hass=hass,
        session=session,
        entry=entry,
        api_url=entry.data.get(CONF_API_URL, DEFAULT_API_URL),
        token=entry.data[CONF_TOKEN],
    )
    devices = _resolve_devices(entry)
    custom_map = _custom_entities(entry)

    coordinators: dict[str, ViomiCoordinator] = {}
    failed: list[str] = []
    for did, info in devices.items():
        device = ViomiDeviceInfo(
            did=did,
            name=info.get("name") or "",
            model=info.get("model") or "",
            product_type=info.get("product_type") or "",
            online=bool(info.get("online", True)),
        )
        client = ViomiClient(
            session=session,
            token=account.token,
            did=did,
            api_url=entry.data.get(CONF_API_URL, DEFAULT_API_URL),
        )
        account.register_client(client)

        try:
            profile = _build_profile(device, custom_map.get(did, []))
        except ValueError as err:
            _LOGGER.error("无法为设备 %s 选择组件: %s", did, err)
            failed.append(did)
            continue

        coordinator = ViomiCoordinator(hass, client, device, account, profile)
        try:
            await coordinator.async_config_entry_first_refresh()
        except ConfigEntryNotReady as err:
            # One offline device must not take the whole account entry down:
            # its entities will show unavailable until the cloud recovers.
            _LOGGER.warning(
                "云米设备 %s(%s) 首次刷新失败，将显示为不可用: %s",
                device.name, did, err,
            )
            failed.append(did)
        coordinators[did] = coordinator

    if not coordinators or len(failed) == len(devices):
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
    """Reload the entry when the device or custom-entity set changes.

    Token renewals also bump entry.data, but they are applied hot on the
    running clients, so a reload is only needed when the selection differs
    from what is currently running.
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
