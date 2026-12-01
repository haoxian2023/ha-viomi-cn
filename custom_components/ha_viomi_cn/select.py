"""Select platform for the Viomi (云米) integration.

Builds one select per :class:`ViomiSelectDescription` the device profile
declares, so a new device class needs no changes here.
"""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ViomiEntity
from .entity_descriptions import ViomiSelectDescription


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiSelect(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in coordinator.profile.selects()
    ]
    async_add_entities(entities)


class ViomiSelect(ViomiEntity, SelectEntity):
    """An enum property exposed as a select."""

    def __init__(self, coordinator, description: ViomiSelectDescription) -> None:
        super().__init__(coordinator, description.key)
        self._description = description
        self._attr_name = description.name
        self._attr_icon = description.icon
        self._attr_options = list(description.options_map.values())
        self._attr_entity_registry_enabled_default = (
            description.entity_registry_enabled_default
        )

    @property
    def current_option(self) -> str | None:
        value = self._description.read(self.coordinator.data or {})
        return self._description.options_map.get(value)

    async def async_select_option(self, option: str) -> None:
        reverse = {label: value for value, label in self._description.options_map.items()}
        value = reverse[option]
        values = {self._description.prop: value}
        if self._description.extra_on is not None:
            values.update(self._description.extra_on(value))
        await self.coordinator.async_set_properties(values)
