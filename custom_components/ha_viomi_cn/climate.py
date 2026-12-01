"""Climate platform for the Viomi (云米) integration.

Driven entirely by each profile's :class:`ViomiClimateSpec`, so a new device
class only has to declare a spec — this module never needs to change.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

try:
    # Present on every HA version this integration targets.
    from homeassistant.components.climate.const import ATTR_HVAC_MODE
except ImportError:  # pragma: no cover - extremely old HA fallback
    ATTR_HVAC_MODE = "hvac_mode"

from .entity import ViomiEntity

HA_HVAC_MODES = [
    HVACMode.OFF,
    HVACMode.AUTO,
    HVACMode.COOL,
    HVACMode.HEAT,
    HVACMode.DRY,
    HVACMode.FAN_ONLY,
]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    entities = []
    for coordinator in entry.runtime_data.coordinators.values():
        for index, spec in enumerate(coordinator.profile.climate_specs()):
            entities.append(ViomiClimate(coordinator, spec, index))
    async_add_entities(entities)


class ViomiClimate(ViomiEntity, ClimateEntity):
    """A Viomi climate device, described by its profile's spec."""

    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator, spec, index: int = 0) -> None:
        super().__init__(coordinator, "climate" if index == 0 else f"climate_{index}")
        self._spec = spec

        self._attr_hvac_modes = [HVACMode.OFF] + [
            HVACMode(mode) for mode in spec.hvac_map.values() if mode
        ]
        self._attr_min_temp = spec.min_temp
        self._attr_max_temp = spec.max_temp
        self._attr_target_temperature_step = spec.temp_step

        features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
        )
        if spec.fan_map:
            self._attr_fan_modes = list(spec.fan_map.values())
            features |= ClimateEntityFeature.FAN_MODE
        if spec.ud_swing_map:
            self._attr_swing_modes = list(spec.ud_swing_map.values())
            features |= ClimateEntityFeature.SWING_MODE
        if spec.lr_swing_map:
            self._attr_swing_horizontal_modes = list(spec.lr_swing_map.values())
            features |= ClimateEntityFeature.SWING_HORIZONTAL_MODE
        self._attr_supported_features = features

    # -- reverse lookups ----------------------------------------------------

    def _reverse(self, mapping: dict[int, str]) -> dict[str, int]:
        return {label: value for value, label in mapping.items()}

    # -- state --------------------------------------------------------------

    @property
    def hvac_mode(self) -> HVACMode:
        if not self._value(self._spec.power):
            return HVACMode.OFF
        raw = self._value(self._spec.mode)
        label = self._spec.hvac_map.get(raw)
        return HVACMode(label) if label else HVACMode.AUTO

    @property
    def current_temperature(self) -> float | None:
        return self._value(self._spec.current_temp)

    @property
    def target_temperature(self) -> float | None:
        return self._value(self._spec.target_temp)

    @property
    def fan_mode(self) -> str | None:
        return self._spec.fan_map.get(self._value(self._spec.fan_speed))

    @property
    def swing_mode(self) -> str | None:
        return self._spec.ud_swing_map.get(self._value(self._spec.ud_swing_mode))

    @property
    def swing_horizontal_mode(self) -> str | None:
        return self._spec.lr_swing_map.get(self._value(self._spec.lr_swing_mode))

    # -- commands -----------------------------------------------------------

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
            return
        mode_value = self._reverse(self._spec.hvac_map).get(str(hvac_mode))
        if mode_value is None:
            raise ValueError(f"Unsupported HVAC mode: {hvac_mode}")
        await self.coordinator.async_set_properties(
            {self._spec.power: True, self._spec.mode: mode_value}
        )

    async def async_turn_on(self) -> None:
        """Turn on while retaining the last selected operating mode."""
        mode = self._value(self._spec.mode)
        if mode not in self._spec.hvac_map:
            # Auto is the safest fallback for an unknown device value.
            mode = next(iter(self._spec.hvac_map), 1)
        await self.coordinator.async_set_properties(
            {self._spec.power: True, self._spec.mode: mode}
        )

    async def async_turn_off(self) -> None:
        await self.coordinator.async_set_properties({self._spec.power: False})

    async def async_toggle(self) -> None:
        if self.hvac_mode == HVACMode.OFF:
            await self.async_turn_on()
        else:
            await self.async_turn_off()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        temperature = max(
            self._spec.min_temp, min(self._spec.max_temp, temperature)
        )
        await self.coordinator.async_set_properties(
            {self._spec.power: True, self._spec.target_temp: temperature}
        )
        hvac_mode = kwargs.get(ATTR_HVAC_MODE)
        if hvac_mode is not None:
            await self.async_set_hvac_mode(hvac_mode)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if self._spec.fan_speed is None:
            return
        value = self._reverse(self._spec.fan_map)[fan_mode]
        await self.coordinator.async_set_properties({self._spec.fan_speed: value})

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        if self._spec.ud_swing_mode is None:
            return
        value = self._reverse(self._spec.ud_swing_map)[swing_mode]
        values: dict[tuple[int, int], Any] = {self._spec.ud_swing_mode: value}
        if self._spec.ud_swing_on is not None:
            # Values above the threshold are real sweeps; the rest are fixed
            # louvre positions. Mirrors the original flow's derivation.
            values[self._spec.ud_swing_on] = value > self._spec.swing_sweep_threshold
        await self.coordinator.async_set_properties(values)

    async def async_set_swing_horizontal_mode(self, swing_horizontal_mode: str) -> None:
        if self._spec.lr_swing_mode is None:
            return
        value = self._reverse(self._spec.lr_swing_map)[swing_horizontal_mode]
        values: dict[tuple[int, int], Any] = {self._spec.lr_swing_mode: value}
        if self._spec.lr_swing_on is not None:
            values[self._spec.lr_swing_on] = value > self._spec.swing_sweep_threshold
        await self.coordinator.async_set_properties(values)
