"""Button platform for the Viomi (云米) integration.

Builds one button per :class:`ViomiButtonDescription` the device profile
declares. A description either writes fixed properties or bumps a numeric
property by a step, which covers both "scene-like" actions and +/- controls.
"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ViomiEntity
from .entity_descriptions import ViomiButtonDescription


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = [
        ViomiButton(coordinator, description)
        for coordinator in entry.runtime_data.coordinators.values()
        for description in coordinator.profile.buttons()
    ]
    async_add_entities(entities)


class ViomiButton(ViomiEntity, ButtonEntity):
    """A stateless action exposed to Home Assistant."""

    def __init__(self, coordinator, description: ViomiButtonDescription) -> None:
        super().__init__(coordinator, description.key)
        self._description = description
        self._attr_name = description.name
        self._attr_icon = description.icon
        self._attr_entity_registry_enabled_default = (
            description.entity_registry_enabled_default
        )

    async def async_press(self) -> None:
        description = self._description

        if description.require_prop is not None:
            if not self._value(description.require_prop):
                return

        if description.set_props:
            await self.coordinator.async_set_properties(dict(description.set_props))
            return

        if description.step_prop is not None:
            current = self._value(description.step_prop)
            if current is None:
                current = description.min_value or 0
            new_value = current + description.step
            if description.min_value is not None:
                new_value = max(description.min_value, new_value)
            if description.max_value is not None:
                new_value = min(description.max_value, new_value)
            await self.coordinator.async_set_properties(
                {description.step_prop: new_value}
            )
