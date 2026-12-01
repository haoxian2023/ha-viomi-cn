"""Select platform for the Viomi Air Conditioner integration."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    FRESH_AIR_MAP,
    FRESH_AIR_MAP_REV,
    LR_SWING_MAP,
    LR_SWING_MAP_REV,
    PROP_FRESH_AIR,
    PROP_LR_SWING_MODE,
    PROP_LR_SWING_ON,
)
from .entity import ViomiEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = []
    for coordinator in entry.runtime_data.coordinators.values():
        entities.extend(
            [
                ViomiLRSwingSelect(coordinator),
                ViomiFreshAirSelect(coordinator),
            ]
        )
    async_add_entities(entities)


class ViomiLRSwingSelect(ViomiEntity, SelectEntity):
    """左右扫风功能 - left/right louvre position/sweep."""

    _attr_name = "左右扫风功能"
    _attr_options = list(LR_SWING_MAP.values())

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "lr_swing_mode")

    @property
    def current_option(self) -> str | None:
        return LR_SWING_MAP.get(self._value(PROP_LR_SWING_MODE))

    async def async_select_option(self, option: str) -> None:
        mode_value = LR_SWING_MAP_REV[option]
        await self.coordinator.async_set_properties(
            {
                PROP_LR_SWING_MODE: mode_value,
                # Modes 6-9 sweep, 0-5 are fixed positions - same rule the
                # original flow used to derive the swing-on sub-property.
                PROP_LR_SWING_ON: mode_value > 5,
            }
        )


class ViomiFreshAirSelect(ViomiEntity, SelectEntity):
    """新风功能 - fresh-air fan speed."""

    _attr_name = "新风功能"
    _attr_options = list(FRESH_AIR_MAP.values())

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "fresh_air")

    @property
    def current_option(self) -> str | None:
        return FRESH_AIR_MAP.get(self._value(PROP_FRESH_AIR))

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_properties(
            {PROP_FRESH_AIR: FRESH_AIR_MAP_REV[option]}
        )
