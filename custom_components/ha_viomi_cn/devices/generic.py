"""Generic fallback profile (通用设备).

Handles any Viomi device that no specific profile claims. It exposes nothing
by itself, but it is the entry point for user-defined entities: whatever the
user declares in the options flow (custom sensor/switch/select/button on a raw
``(siid, piid)``) is driven through this profile.

This is what makes "bring in a new device without writing Python" possible:
select the device in the config flow, then add the entities you need by
property address. When a device type gets enough use, promote it to a
dedicated profile under ``devices/`` (see ``air_conditioner.py``).
"""
from __future__ import annotations

from ..device_profile import ViomiDeviceProfile, register_profile
from ..entity_descriptions import PropKey


@register_profile
class GenericDeviceProfile(ViomiDeviceProfile):
    """兜底组件：仅提供用户自定义实体。"""

    device_type = "generic"
    display_name = "通用设备（自定义实体）"
    fallback = True

    def __init__(self, device) -> None:
        super().__init__(device)
        # Custom entities are injected by the coordinator once the entry's
        # options have been parsed; nothing is declared statically here.
        self._custom: dict[str, list] = {}

    def set_custom_entities(self, platform: str, descriptions: list) -> None:
        """Attach user-defined descriptions for one platform."""
        self._custom[platform] = descriptions

    def _for(self, platform: str) -> tuple:
        return tuple(self._custom.get(platform, ()))

    def sensors(self):
        return self._for("sensor")

    def binary_sensors(self):
        return self._for("binary_sensor")

    def switches(self):
        return self._for("switch")

    def selects(self):
        return self._for("select")

    def buttons(self):
        return self._for("button")

    @property
    def poll_props(self) -> tuple[PropKey, ...]:
        """Poll exactly the properties the user asked for."""
        return tuple(self.collect_poll_props())
