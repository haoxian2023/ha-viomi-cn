"""Sensor platform for the Viomi (云米) integration.

Builds one sensor per :class:`ViomiSensorDescription` the device profile
declares, so a new device class needs no changes here.
"""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ViomiEntity
from .entity_descriptions import ViomiSensorDescription


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiSensor(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in coordinator.profile.sensors()
    ]
    async_add_entities(entities)


class ViomiSensor(ViomiEntity, SensorEntity):
    """A read-only value from the device."""

    def __init__(self, coordinator, description: ViomiSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self._description = description
        self._attr_name = description.name
        self._attr_icon = description.icon
        self._attr_entity_registry_enabled_default = (
            description.entity_registry_enabled_default
        )
        if description.device_class:
            self._attr_device_class = description.device_class
        if description.unit_of_measurement:
            self._attr_native_unit_of_measurement = description.unit_of_measurement
        if description.state_class:
            self._attr_state_class = description.state_class
        if description.suggested_display_precision is not None:
            self._attr_suggested_display_precision = (
                description.suggested_display_precision
            )

    @property
    def native_value(self):
        return self._description.read(self.coordinator.data or {})
