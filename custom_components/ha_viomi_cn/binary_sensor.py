"""Binary sensor platform for the Viomi Air Conditioner integration."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import PROP_LR_SWING_ON, PROP_UD_SWING_ON
from .entity import ViomiEntity

BINARY_SENSORS: list[tuple[str, str, tuple[int, int]]] = [
    ("lr_swing_on", "左右扫风", PROP_LR_SWING_ON),
    ("ud_swing_on", "上下扫风", PROP_UD_SWING_ON),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiBinarySensor(coordinator, key, name, prop)
        for coordinator in entry.runtime_data.coordinators.values()
        for key, name, prop in BINARY_SENSORS
    ]
    async_add_entities(entities)


class ViomiBinarySensor(ViomiEntity, BinarySensorEntity):
    """Read-only boolean state, mirrors the original `ha-mqtt-binary_sensor` nodes."""

    def __init__(
        self, coordinator, key: str, name: str, prop: tuple[int, int]
    ) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._prop = prop

    @property
    def is_on(self) -> bool | None:
        value = self._value(self._prop)
        return None if value is None else bool(value)
