"""Button platform for the Viomi Air Conditioner integration."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import MAX_TEMP, MIN_TEMP, PROP_POWER, PROP_TARGET_TEMP
from .entity import ViomiEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = []
    for coordinator in entry.runtime_data.coordinators.values():
        entities.extend(
            [
                ViomiTempStepButton(coordinator, "temp_up", "调高温度", 1),
                ViomiTempStepButton(coordinator, "temp_down", "调低温度", -1),
            ]
        )
    async_add_entities(entities)


class ViomiTempStepButton(ViomiEntity, ButtonEntity):
    """Bumps target temperature by +/-1 degree.

    Mirrors the original flow's two button nodes, which only fired the
    HTTP request while the cached power state (`flow.get('onf')`) was on.
    """

    def __init__(self, coordinator, key: str, name: str, step: int) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._step = step

    async def async_press(self) -> None:
        if not self._value(PROP_POWER):
            return
        current = self._value(PROP_TARGET_TEMP)
        if current is None:
            current = MIN_TEMP
        new_temp = max(MIN_TEMP, min(MAX_TEMP, current + self._step))
        await self.coordinator.async_set_properties({PROP_TARGET_TEMP: new_temp})
