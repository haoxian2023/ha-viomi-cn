"""Switch platform for the Viomi (云米) integration.

Builds one switch per :class:`ViomiSwitchDescription` the device profile
declares, so a new device class needs no changes here.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ViomiEntity
from .entity_descriptions import ViomiSwitchDescription


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiSwitch(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in coordinator.profile.switches()
    ]
    async_add_entities(entities)


class ViomiSwitch(ViomiEntity, SwitchEntity):
    """Generic boolean property exposed as a switch."""

    def __init__(self, coordinator, description: ViomiSwitchDescription) -> None:
        super().__init__(coordinator, description.key)
        self._description = description
        self._attr_name = description.name
        self._attr_icon = description.icon
        self._attr_entity_registry_enabled_default = (
            description.entity_registry_enabled_default
        )

    @property
    def is_on(self) -> bool | None:
        value = self._description.read(self.coordinator.data or {})
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        values = {self._description.prop: self._description.on_value}
        values.update(self._description.extra_on)
        await self.coordinator.async_set_properties(values)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_properties(
            {self._description.prop: self._description.off_value}
        )
