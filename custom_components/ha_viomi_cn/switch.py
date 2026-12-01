"""Switch platform for the Viomi Air Conditioner integration.

Each entry corresponds to one `ha-mqtt-switch` node in the original flow.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    PROP_AI_MODE,
    PROP_ECO,
    PROP_LIGHT,
    PROP_POWER,
    PROP_SELF_CLEAN,
    PROP_SLEEP,
    PROP_VOICE,
)
from .entity import ViomiEntity

# (unique key suffix, display name, property)
SWITCHES: list[tuple[str, str, tuple[int, int]]] = [
    ("power", "电源", PROP_POWER),
    ("light", "灯光", PROP_LIGHT),
    ("sleep", "睡眠模式", PROP_SLEEP),
    ("voice", "语音开关", PROP_VOICE),
    # 节能模式要在制冷模式下生效 (per the original flow's comment node)
    ("eco", "节能模式", PROP_ECO),
    ("ai_mode", "AI智能", PROP_AI_MODE),
    ("self_clean", "自清洁", PROP_SELF_CLEAN),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiSwitch(coordinator, key, name, prop)
        for coordinator in entry.runtime_data.coordinators.values()
        for key, name, prop in SWITCHES
    ]
    async_add_entities(entities)


class ViomiSwitch(ViomiEntity, SwitchEntity):
    """Generic boolean property exposed as a switch."""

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

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_properties({self._prop: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_properties({self._prop: False})
