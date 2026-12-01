"""Binary sensor platform for the Viomi (云米) integration.

Builds one binary sensor per :class:`ViomiBinarySensorDescription` the device
profile declares, so a new device class needs no changes here.
"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ViomiEntity
from .entity_descriptions import ViomiBinarySensorDescription


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiBinarySensor(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in coordinator.profile.binary_sensors()
    ]
    async_add_entities(entities)


class ViomiBinarySensor(ViomiEntity, BinarySensorEntity):
    """Read-only boolean state."""

    def __init__(self, coordinator, description: ViomiBinarySensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self._description = description
        self._attr_name = description.name
        self._attr_icon = description.icon
        self._attr_entity_registry_enabled_default = (
            description.entity_registry_enabled_default
        )
        if description.device_class:
            self._attr_device_class = description.device_class

    @property
    def is_on(self) -> bool | None:
        value = self._description.read(self.coordinator.data or {})
        return None if value is None else bool(value)
