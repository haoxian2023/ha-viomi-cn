"""Device profile registry for the Viomi (云米) integration.

A *device profile* describes one class of Viomi device (air conditioner,
airer, water purifier, ...). Profiles are discovered automatically from the
``devices`` package, so adding support for a new device type means dropping a
new module in there — nothing else in the integration has to change.

Minimal contract for a new profile::

    from ..device_profile import ViomiDeviceProfile, register_profile
    from ..entity_descriptions import ViomiSensorDescription

    @register_profile
    class MyDeviceProfile(ViomiDeviceProfile):
        device_type = "my-device"           # unique id
        display_name = "我的设备"            # shown in the UI
        models = ("viomi.mydevice.",)       # model prefixes it claims
        product_types = ("my-product-type",)

        @property
        def poll_props(self):               # (siid, piid) tuples to poll
            return [(2, 1), (2, 2)]

        def sensors(self):
            return [ViomiSensorDescription(key="foo", name="Foo", prop=(2, 2))]

Registration is automatic via ``__init_subclass__``; the decorator is only
there to make the intent explicit at the call site.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

from .entity_descriptions import (
    PropKey,
    ViomiBinarySensorDescription,
    ViomiButtonDescription,
    ViomiClimateSpec,
    ViomiEntityDescription,
    ViomiSelectDescription,
    ViomiSensorDescription,
    ViomiSwitchDescription,
)

_LOGGER = logging.getLogger(__name__)

_REGISTRY: dict[str, type["ViomiDeviceProfile"]] = {}


@dataclass
class ViomiDeviceInfo:
    """One device as reported by the account's device list."""

    did: str
    name: str = ""
    model: str = ""
    product_type: str = ""
    online: bool = True
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api(cls, dev: dict[str, Any]) -> "ViomiDeviceInfo":
        return cls(
            did=str(dev.get("did", "")),
            name=str(dev.get("name") or ""),
            model=str(dev.get("model") or ""),
            product_type=str(dev.get("product_type") or ""),
            online=bool(dev.get("online", True)),
            raw=dev,
        )

    @property
    def label(self) -> str:
        """Human-readable label for the config flow."""
        bits = [self.name or self.did]
        if self.model:
            bits.append(self.model)
        if not self.online:
            bits.append("离线")
        return " · ".join(bits)


class ViomiDeviceProfile:
    """Base class describing one class of Viomi device.

    Subclasses declare *what* the device exposes; the platform modules handle
    *how* to build the Home Assistant entities. A profile that only needs
    read/write properties can be implemented purely with descriptions and
    never touch a platform module.
    """

    #: Unique, stable identifier for this profile.
    device_type: ClassVar[str] = ""
    #: Name shown in the config/options flow.
    display_name: ClassVar[str] = ""
    #: Model prefixes claimed by this profile (longest match wins).
    models: ClassVar[tuple[str, ...]] = ()
    #: ``productTypeName`` values claimed by this profile.
    product_types: ClassVar[tuple[str, ...]] = ()
    #: Profile used when nothing else matches; at most one should set this.
    fallback: ClassVar[bool] = False

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if cls.device_type:
            _REGISTRY[cls.device_type] = cls

    def __init__(self, device: ViomiDeviceInfo) -> None:
        self.device = device

    # -- metadata -----------------------------------------------------------

    @property
    def model(self) -> str:
        return self.device.model

    @classmethod
    def matches(cls, device: ViomiDeviceInfo) -> bool:
        """Return True when this profile can drive *device*."""
        model = (device.model or "").lower()
        ptype = (device.product_type or "").lower()
        if any(model.startswith(prefix.lower()) for prefix in cls.models):
            return True
        if any(ptype == candidate.lower() for candidate in cls.product_types):
            return True
        return False

    # -- what to poll -------------------------------------------------------

    @property
    def poll_props(self) -> Sequence[PropKey]:
        """Properties to fetch from the cloud on every poll."""
        return self.collect_poll_props()

    def collect_poll_props(self) -> list[PropKey]:
        """Default polling set: every property referenced by any description."""
        props: list[PropKey] = []
        seen: set[PropKey] = set()

        def add(prop: PropKey | None) -> None:
            if prop is not None and prop not in seen:
                seen.add(prop)
                props.append(prop)

        for desc in self.all_descriptions():
            add(desc.prop)
        for spec in self.climate_specs():
            for prop in (
                spec.power, spec.mode, spec.target_temp, spec.current_temp,
                spec.fan_speed, spec.ud_swing_mode, spec.ud_swing_on,
                spec.lr_swing_mode, spec.lr_swing_on,
            ):
                add(prop)
        return props

    # -- entities -----------------------------------------------------------

    def climate_specs(self) -> Sequence[ViomiClimateSpec]:
        """Climate entities exposed by this device (usually zero or one)."""
        return ()

    def sensors(self) -> Sequence[ViomiSensorDescription]:
        return ()

    def binary_sensors(self) -> Sequence[ViomiBinarySensorDescription]:
        return ()

    def switches(self) -> Sequence[ViomiSwitchDescription]:
        return ()

    def selects(self) -> Sequence[ViomiSelectDescription]:
        return ()

    def buttons(self) -> Sequence[ViomiButtonDescription]:
        return ()

    def all_descriptions(self) -> Iterable[ViomiEntityDescription]:
        """Every non-climate description, for polling and duplicate checks."""
        yield from self.sensors()
        yield from self.binary_sensors()
        yield from self.switches()
        yield from self.selects()
        yield from self.buttons()


# --- registry ---------------------------------------------------------------


def register_profile(cls: type[ViomiDeviceProfile]) -> type[ViomiDeviceProfile]:
    """Explicit registration decorator (registration is also automatic)."""
    if not cls.device_type:
        raise ValueError(f"{cls.__name__} 必须定义 device_type")
    _REGISTRY[cls.device_type] = cls
    return cls


def loaded_profiles() -> dict[str, type[ViomiDeviceProfile]]:
    """Return every registered profile, importing the ``devices`` package."""
    if not _REGISTRY:
        _import_builtin_profiles()
    return dict(_REGISTRY)


def _import_builtin_profiles() -> None:
    """Import every module under ``devices/`` so profiles self-register."""
    from . import devices as devices_pkg

    for mod in pkgutil.iter_modules(devices_pkg.__path__):
        if mod.name.startswith("_"):
            continue
        importlib.import_module(f"{devices_pkg.__name__}.{mod.name}")
        _LOGGER.debug("已加载云米设备组件: %s", mod.name)


def resolve_profile(device: ViomiDeviceInfo) -> ViomiDeviceProfile:
    """Pick the best profile for *device*, falling back to the generic one."""
    profiles = loaded_profiles()

    # Longest model prefix wins so a specific profile can override a generic.
    best: tuple[int, type[ViomiDeviceProfile]] | None = None
    for cls in profiles.values():
        if cls.fallback or not cls.matches(device):
            continue
        score = max(
            (len(p) for p in cls.models if device.model.lower().startswith(p.lower())),
            default=0,
        )
        if best is None or score > best[0]:
            best = (score, cls)

    if best is not None:
        return best[1](device)

    for cls in profiles.values():
        if cls.fallback:
            return cls(device)

    raise ValueError(f"没有可处理该设备的组件: {device.model or device.did}")


def supported_device_types() -> list[tuple[str, str]]:
    """``[(device_type, display_name)]`` for UI listings."""
    return sorted(
        (cls.device_type, cls.display_name or cls.device_type)
        for cls in loaded_profiles().values()
    )
