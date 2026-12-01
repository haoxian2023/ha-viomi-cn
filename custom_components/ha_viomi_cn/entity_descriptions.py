"""Entity description layer for the Viomi (云米) integration.

Every device profile describes *what* it exposes as a list of frozen
descriptions; the platform modules only know *how* to turn a description into
a Home Assistant entity. Adding a new device type therefore means writing one
profile module under ``devices/`` — no platform code has to change.

The same descriptions are reused for user-defined custom entities declared in
the options flow, so a user can expose a raw ``(siid, piid)`` pair as a
sensor/switch/select/button without touching Python at all.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# A Viomi property address: (siid, piid).
PropKey = tuple[int, int]


@dataclass(frozen=True, kw_only=True)
class ViomiEntityDescription:
    """Fields shared by every platform description."""

    key: str
    """Stable suffix for the entity's unique_id; must be unique per device."""

    name: str | None = None
    """Friendly name. ``None`` means "use the device name" (main entity)."""

    icon: str | None = None
    entity_registry_enabled_default: bool = True

    prop: PropKey | None = None
    """Primary property this entity reads."""

    value_fn: Callable[[Any], Any] | None = None
    """Optional transform applied to the raw property value when reading."""

    def read(self, data: dict[PropKey, Any]) -> Any:
        """Return the transformed value of :attr:`prop` from *data*."""
        if self.prop is None:
            return None
        value = data.get(self.prop)
        if isinstance(value, str) and value.lower() in {"none", "null", ""}:
            value = None
        return self.value_fn(value) if self.value_fn else value


@dataclass(frozen=True, kw_only=True)
class ViomiSwitchDescription(ViomiEntityDescription):
    """A writable boolean property."""

    on_value: Any = True
    off_value: Any = False
    extra_on: dict[PropKey, Any] = field(default_factory=dict)
    """Additional properties written alongside the on value."""


@dataclass(frozen=True, kw_only=True)
class ViomiSensorDescription(ViomiEntityDescription):
    """A read-only value."""

    device_class: str | None = None
    unit_of_measurement: str | None = None
    state_class: str | None = None
    suggested_display_precision: int | None = None


@dataclass(frozen=True, kw_only=True)
class ViomiBinarySensorDescription(ViomiEntityDescription):
    """A read-only boolean value."""

    device_class: str | None = None


@dataclass(frozen=True, kw_only=True)
class ViomiSelectDescription(ViomiEntityDescription):
    """An enum property exposed as a select."""

    options_map: dict[int, str] = field(default_factory=dict)
    extra_on: Callable[[int], dict[PropKey, Any]] | None = None
    """Derive companion properties from the selected enum value."""


@dataclass(frozen=True, kw_only=True)
class ViomiButtonDescription(ViomiEntityDescription):
    """A stateless action.

    Either ``set_props`` (write fixed values) or ``step_prop`` (bump a numeric
    property by ``step``) must be provided.
    """

    set_props: dict[PropKey, Any] = field(default_factory=dict)
    step_prop: PropKey | None = None
    step: float = 1
    min_value: float | None = None
    max_value: float | None = None
    require_prop: PropKey | None = None
    """Only act while this property is truthy (mirrors the original flow)."""


@dataclass(frozen=True, kw_only=True)
class ViomiClimateSpec:
    """Everything the climate platform needs, declared by the profile."""

    power: PropKey
    mode: PropKey
    target_temp: PropKey
    current_temp: PropKey | None = None
    fan_speed: PropKey | None = None
    hvac_map: dict[int, str] = field(default_factory=dict)
    fan_map: dict[int, str] = field(default_factory=dict)
    ud_swing_mode: PropKey | None = None
    ud_swing_on: PropKey | None = None
    ud_swing_map: dict[int, str] = field(default_factory=dict)
    lr_swing_mode: PropKey | None = None
    lr_swing_on: PropKey | None = None
    lr_swing_map: dict[int, str] = field(default_factory=dict)
    min_temp: float = 16
    max_temp: float = 31
    temp_step: float = 0.5
    swing_sweep_threshold: int = 5
    """Enum values above this are real sweeps; used to derive the *on* flag."""


# --- custom entity parsing -------------------------------------------------


_CUSTOM_PLATFORMS = {"sensor", "switch", "binary_sensor", "select", "button"}


def _prop(raw: Any, where: str) -> PropKey:
    """Coerce ``[siid, piid]`` / ``{siid, piid}`` into a property key."""
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return (int(raw[0]), int(raw[1]))
    if isinstance(raw, dict) and "siid" in raw and "piid" in raw:
        return (int(raw["siid"]), int(raw["piid"]))
    raise ValueError(f"{where}: 需要 siid/piid，收到 {raw!r}")


def description_from_custom(raw: dict[str, Any], index: int) -> tuple[str, ViomiEntityDescription]:
    """Build a description from one user-declared custom entity.

    Returns ``(platform, description)``. Raises ``ValueError`` with a
    user-facing message when the declaration is malformed.
    """
    where = f"自定义实体 #{index + 1}"
    platform = str(raw.get("platform", "")).strip().lower()
    if platform not in _CUSTOM_PLATFORMS:
        raise ValueError(
            f"{where}: platform 必须是 {sorted(_CUSTOM_PLATFORMS)} 之一，收到 {platform!r}"
        )

    name = raw.get("name")
    if not name:
        raise ValueError(f"{where}: 缺少 name")

    key = str(raw.get("key") or f"custom_{platform}_{index}")

    if platform == "sensor":
        return platform, ViomiSensorDescription(
            key=key,
            name=str(name),
            prop=_prop(raw.get("prop", [raw.get("siid"), raw.get("piid")]), where),
            device_class=raw.get("device_class"),
            unit_of_measurement=raw.get("unit_of_measurement"),
            state_class=raw.get("state_class"),
            icon=raw.get("icon"),
        )

    if platform == "binary_sensor":
        return platform, ViomiBinarySensorDescription(
            key=key,
            name=str(name),
            prop=_prop(raw.get("prop", [raw.get("siid"), raw.get("piid")]), where),
            device_class=raw.get("device_class"),
            icon=raw.get("icon"),
        )

    if platform == "switch":
        return platform, ViomiSwitchDescription(
            key=key,
            name=str(name),
            prop=_prop(raw.get("prop", [raw.get("siid"), raw.get("piid")]), where),
            on_value=raw.get("on_value", True),
            off_value=raw.get("off_value", False),
            icon=raw.get("icon"),
        )

    if platform == "select":
        raw_options = raw.get("options")
        if not isinstance(raw_options, dict) or not raw_options:
            raise ValueError(
                f"{where}: select 需要 options，形如 {{0: 关闭, 1: 自动}}"
            )
        return platform, ViomiSelectDescription(
            key=key,
            name=str(name),
            prop=_prop(raw.get("prop", [raw.get("siid"), raw.get("piid")]), where),
            options_map={int(k): str(v) for k, v in raw_options.items()},
            icon=raw.get("icon"),
        )

    # button
    set_props: dict[PropKey, Any] = {}
    raw_set = raw.get("set_props") or raw.get("set")
    if isinstance(raw_set, dict):
        for prop_raw, value in raw_set.items():
            # Accept both "8,18" and nested {"siid":8,"piid":18} keys.
            if isinstance(prop_raw, str) and "," in prop_raw:
                siid, piid = prop_raw.split(",", 1)
                set_props[(int(siid), int(piid))] = value
            else:
                set_props[_prop(prop_raw, where)] = value
    step_prop = raw.get("step_prop") or raw.get("step")
    if not set_props and step_prop is None:
        raise ValueError(f"{where}: button 需要 set_props 或 step_prop")

    return platform, ViomiButtonDescription(
        key=key,
        name=str(name),
        prop=_prop(raw.get("prop", [raw.get("siid"), raw.get("piid")]), where)
        if raw.get("prop") or raw.get("siid") is not None
        else None,
        icon=raw.get("icon"),
        set_props=set_props,
        step_prop=_prop(step_prop, where) if step_prop is not None else None,
        step=float(raw.get("step_size", 1)),
        min_value=raw.get("min_value"),
        max_value=raw.get("max_value"),
    )
