"""Shared base entity for the Viomi (云米) integration."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import ViomiCoordinator


class ViomiEntity(CoordinatorEntity[ViomiCoordinator]):
    """Base class: ties every platform entity to one HA device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ViomiCoordinator, unique_suffix: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.did}_{unique_suffix}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.did)},
            manufacturer=MANUFACTURER,
            model=coordinator.device_model,
            name=coordinator.device_name,
        )

    def _value(self, prop: tuple[int, int] | None) -> Any:
        """Return a device property value with invalid null strings normalized.

        Some Viomi cloud responses use the literal string ``"none"`` for
        missing numeric properties. Home Assistant numeric entities (for
        example temperature sensors) must return ``None`` rather than a string,
        otherwise state restoration/update raises ValueError.
        """
        if prop is None:
            return None
        value = (self.coordinator.data or {}).get(prop)
        if isinstance(value, str) and value.lower() in {"none", "null", ""}:
            return None
        return value
