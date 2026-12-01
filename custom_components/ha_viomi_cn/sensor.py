"""Sensor platform for the Viomi Air Conditioner integration."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import PROP_ROOM_TEMP, PROP_UNKNOWN_ATTR
from .entity import ViomiEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = []
    for coordinator in entry.runtime_data.coordinators.values():
        entities.extend(
            [
                ViomiTemperatureSensor(coordinator),
                ViomiUnknownAttrSensor(coordinator),
            ]
        )
    async_add_entities(entities)


class ViomiTemperatureSensor(ViomiEntity, SensorEntity):
    """室内温度 - standalone sensor, matches the original flow's 'attr' node
    (which also fed climate.current_temperature)."""

    _attr_name = "室内温度"
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = SensorDeviceClass.TEMPERATURE

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "room_temp")

    @property
    def native_value(self):
        return self._value(PROP_ROOM_TEMP)


class ViomiUnknownAttrSensor(ViomiEntity, SensorEntity):
    """未知属性 - raw passthrough of (siid8, piid10).

    The original flow never determined what this property represents
    either (it was simply dumped into a generic sensor named "未知属性").
    Disabled by default since it's not actionable.
    """

    _attr_name = "未知属性"
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "unknown_attr")

    @property
    def native_value(self):
        return self._value(PROP_UNKNOWN_ATTR)
