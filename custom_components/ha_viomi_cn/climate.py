"""Climate platform for the Viomi Air Conditioner integration.

Equivalent to the original flow's `ha-mqtt-climate` node: power + mode +
target temperature + fan speed + up/down swing all live on one entity.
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

from .const import (
    FAN_MODE_MAP,
    FAN_MODE_MAP_REV,
    HVAC_MODE_MAP,
    HVAC_MODE_MAP_REV,
    MAX_TEMP,
    MIN_TEMP,
    PROP_FAN_SPEED,
    PROP_LR_SWING_MODE,
    PROP_LR_SWING_ON,
    PROP_MODE,
    PROP_POWER,
    PROP_ROOM_TEMP,
    PROP_TARGET_TEMP,
    PROP_UD_SWING_MODE,
    PROP_UD_SWING_ON,
    TEMP_STEP,
    UD_SWING_MAP,
    UD_SWING_MAP_REV,
    LR_SWING_MAP,
    LR_SWING_MAP_REV,
)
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
    async_add_entities(
        ViomiClimate(coordinator)
        for coordinator in entry.runtime_data.coordinators.values()
    )


class ViomiClimate(ViomiEntity, ClimateEntity):
    """The air conditioner itself."""

    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = HA_HVAC_MODES
    _attr_fan_modes = list(FAN_MODE_MAP.values())
    _attr_swing_modes = list(UD_SWING_MAP.values())
    _attr_swing_horizontal_modes = list(LR_SWING_MAP.values())
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_target_temperature_step = TEMP_STEP
    # Explicitly expose all controls supported by the physical AC.
    # Home Assistant 2024.2+ requires TURN_ON / TURN_OFF feature flags for
    # climate.turn_on / climate.turn_off, and climate.toggle is then provided
    # by ClimateEntity. HVACMode.OFF remains supported as well.
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.SWING_MODE
        | ClimateEntityFeature.SWING_HORIZONTAL_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "climate")

    @property
    def hvac_mode(self) -> HVACMode:
        if not self._value(PROP_POWER):
            return HVACMode.OFF
        return HVAC_MODE_MAP.get(self._value(PROP_MODE), HVACMode.AUTO)

    @property
    def current_temperature(self) -> float | None:
        return self._value(PROP_ROOM_TEMP)

    @property
    def target_temperature(self) -> float | None:
        return self._value(PROP_TARGET_TEMP)

    @property
    def fan_mode(self) -> str | None:
        return FAN_MODE_MAP.get(self._value(PROP_FAN_SPEED))

    @property
    def swing_mode(self) -> str | None:
        return UD_SWING_MAP.get(self._value(PROP_UD_SWING_MODE))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
            return
        mode_value = HVAC_MODE_MAP_REV.get(hvac_mode)
        if mode_value is None:
            raise ValueError(f"Unsupported Viomi HVAC mode: {hvac_mode}")
        await self.coordinator.async_set_properties(
            {PROP_POWER: True, PROP_MODE: mode_value}
        )

    async def async_turn_on(self) -> None:
        """Turn the AC on while retaining its last selected operating mode."""
        mode = self._value(PROP_MODE)
        if mode not in HVAC_MODE_MAP:
            mode = 1  # Auto is the safest fallback for an unknown device value.
        await self.coordinator.async_set_properties(
            {PROP_POWER: True, PROP_MODE: mode}
        )

    async def async_turn_off(self) -> None:
        """Turn the AC off."""
        await self.coordinator.async_set_properties({PROP_POWER: False})

    async def async_toggle(self) -> None:
        """Toggle the AC power state explicitly for voice assistants."""
        if self.hvac_mode == HVACMode.OFF:
            await self.async_turn_on()
        else:
            await self.async_turn_off()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        temperature = max(MIN_TEMP, min(MAX_TEMP, temperature))
        await self.coordinator.async_set_properties(
            {PROP_POWER: True, PROP_TARGET_TEMP: temperature}
        )
        hvac_mode = kwargs.get(ATTR_HVAC_MODE)
        if hvac_mode is not None:
            await self.async_set_hvac_mode(hvac_mode)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        await self.coordinator.async_set_properties(
            {PROP_FAN_SPEED: FAN_MODE_MAP_REV[fan_mode]}
        )

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        mode_value = UD_SWING_MAP_REV[swing_mode]
        await self.coordinator.async_set_properties(
            {
                PROP_UD_SWING_MODE: mode_value,
                # Modes 6-8 are actual sweeping motions; 0-5 are fixed
                # louvre positions - this mirrors the original flow's
                # "swing = mode > 5" derivation.
                PROP_UD_SWING_ON: mode_value > 5,
            }
        )

    @property
    def swing_horizontal_mode(self) -> str | None:
        return LR_SWING_MAP.get(self._value(PROP_LR_SWING_MODE))

    async def async_set_swing_horizontal_mode(self, swing_horizontal_mode: str) -> None:
        mode_value = LR_SWING_MAP_REV[swing_horizontal_mode]
        await self.coordinator.async_set_properties(
            {
                PROP_LR_SWING_MODE: mode_value,
                # Modes 6-9 are actual sweeping motions; 0-5 are fixed
                # louvre positions. Keep the dedicated swing flag in sync.
                PROP_LR_SWING_ON: mode_value > 5,
            }
        )
