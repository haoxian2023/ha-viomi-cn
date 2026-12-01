"""Air conditioner profile (云米空调).

The first built-in profile, and the reference implementation for new ones.
The property map reproduces, one-to-one, the (siid, piid) pairs the original
Node-RED flow polled every 30 seconds via ``get_properties`` and wrote via
``set_properties``.

Mapping is done by (siid, piid) key rather than by raw array index, which also
fixes a couple of index-drift bugs in the original flow (e.g. the fresh-air
select node read ``result[2]`` — the target-temperature slot — instead of
``result[16]``).
"""
from __future__ import annotations

from ..device_profile import ViomiDeviceProfile, register_profile
from ..entity_descriptions import (
    PropKey,
    ViomiBinarySensorDescription,
    ViomiButtonDescription,
    ViomiClimateSpec,
    ViomiSelectDescription,
    ViomiSensorDescription,
    ViomiSwitchDescription,
)

# --- siid/piid property map -------------------------------------------------
PROP_POWER: PropKey = (2, 1)
PROP_MODE: PropKey = (2, 2)
PROP_ROOM_TEMP: PropKey = (2, 3)
PROP_TARGET_TEMP: PropKey = (2, 4)
PROP_ECO: PropKey = (2, 7)
PROP_SLEEP: PropKey = (2, 13)
PROP_FAN_SPEED: PropKey = (3, 2)
PROP_LR_SWING_ON: PropKey = (3, 3)
PROP_UD_SWING_ON: PropKey = (3, 4)
PROP_LR_SWING_MODE: PropKey = (3, 5)
PROP_UD_SWING_MODE: PropKey = (3, 6)
PROP_LIGHT: PropKey = (6, 1)
PROP_VOICE: PropKey = (8, 4)
PROP_AI_MODE: PropKey = (8, 5)
PROP_SELF_CLEAN: PropKey = (8, 9)
PROP_UNKNOWN_ATTR: PropKey = (8, 10)
PROP_FRESH_AIR: PropKey = (8, 14)

# --- value <-> label maps (labels in Chinese to match the device UI) --------
HVAC_MODE_MAP = {1: "auto", 2: "cool", 3: "heat", 4: "dry", 5: "fan_only"}

FAN_MODE_MAP = {0: "自动", 1: "静音", 2: "低速", 3: "中速", 4: "高速", 5: "超强"}

UD_SWING_MAP = {
    0: "关闭",
    1: "上定格",
    2: "偏上定格",
    3: "中定格",
    4: "偏下定格",
    5: "下定格",
    6: "上扫风",
    7: "下扫风",
    8: "上下扫风",
}

LR_SWING_MAP = {
    0: "关闭",
    1: "左定格",
    2: "偏左定格",
    3: "中定格",
    4: "偏右定格",
    5: "右定格",
    6: "左扫风",
    7: "中扫风",
    8: "右扫风",
    9: "全扫风",
}

FRESH_AIR_MAP = {0: "关闭", 1: "自动", 2: "低速", 3: "中速", 4: "高速"}

MIN_TEMP = 16
MAX_TEMP = 31
TEMP_STEP = 0.5


@register_profile
class AirConditionerProfile(ViomiDeviceProfile):
    """云米空调 (Viomi air conditioner)."""

    device_type = "air_conditioner"
    display_name = "云米空调"
    models = ("viomi.aircondition.", "viot.aircondition.")
    product_types = ("air-conditioner",)

    # -- climate ------------------------------------------------------------

    def climate_specs(self) -> tuple[ViomiClimateSpec, ...]:
        return (
            ViomiClimateSpec(
                power=PROP_POWER,
                mode=PROP_MODE,
                target_temp=PROP_TARGET_TEMP,
                current_temp=PROP_ROOM_TEMP,
                fan_speed=PROP_FAN_SPEED,
                hvac_map=HVAC_MODE_MAP,
                fan_map=FAN_MODE_MAP,
                ud_swing_mode=PROP_UD_SWING_MODE,
                ud_swing_on=PROP_UD_SWING_ON,
                ud_swing_map=UD_SWING_MAP,
                lr_swing_mode=PROP_LR_SWING_MODE,
                lr_swing_on=PROP_LR_SWING_ON,
                lr_swing_map=LR_SWING_MAP,
                min_temp=MIN_TEMP,
                max_temp=MAX_TEMP,
                temp_step=TEMP_STEP,
                swing_sweep_threshold=5,
            ),
        )

    # -- companion entities -------------------------------------------------

    def sensors(self) -> tuple[ViomiSensorDescription, ...]:
        return (
            ViomiSensorDescription(
                key="room_temp",
                name="室内温度",
                prop=PROP_ROOM_TEMP,
                device_class="temperature",
                unit_of_measurement="°C",
                state_class="measurement",
            ),
            ViomiSensorDescription(
                key="unknown_attr",
                name="未知属性",
                prop=PROP_UNKNOWN_ATTR,
                # The original flow never identified this property either;
                # keep it available but out of the way.
                entity_registry_enabled_default=False,
            ),
        )

    def binary_sensors(self) -> tuple[ViomiBinarySensorDescription, ...]:
        return (
            ViomiBinarySensorDescription(
                key="lr_swing_on", name="左右扫风", prop=PROP_LR_SWING_ON
            ),
            ViomiBinarySensorDescription(
                key="ud_swing_on", name="上下扫风", prop=PROP_UD_SWING_ON
            ),
        )

    def switches(self) -> tuple[ViomiSwitchDescription, ...]:
        return (
            ViomiSwitchDescription(key="power", name="电源", prop=PROP_POWER),
            ViomiSwitchDescription(key="light", name="灯光", prop=PROP_LIGHT),
            ViomiSwitchDescription(key="sleep", name="睡眠模式", prop=PROP_SLEEP),
            ViomiSwitchDescription(key="voice", name="语音开关", prop=PROP_VOICE),
            # 节能模式 only takes effect in cooling mode (per the original flow).
            ViomiSwitchDescription(key="eco", name="节能模式", prop=PROP_ECO),
            ViomiSwitchDescription(key="ai_mode", name="AI智能", prop=PROP_AI_MODE),
            ViomiSwitchDescription(
                key="self_clean", name="自清洁", prop=PROP_SELF_CLEAN
            ),
        )

    def selects(self) -> tuple[ViomiSelectDescription, ...]:
        return (
            ViomiSelectDescription(
                key="lr_swing_mode",
                name="左右扫风功能",
                prop=PROP_LR_SWING_MODE,
                options_map=LR_SWING_MAP,
                # Modes 6-9 sweep, 0-5 are fixed louvre positions.
                extra_on=lambda value: {PROP_LR_SWING_ON: value > 5},
            ),
            ViomiSelectDescription(
                key="fresh_air",
                name="新风功能",
                prop=PROP_FRESH_AIR,
                options_map=FRESH_AIR_MAP,
            ),
        )

    def buttons(self) -> tuple[ViomiButtonDescription, ...]:
        return (
            ViomiButtonDescription(
                key="temp_up",
                name="调高温度",
                step_prop=PROP_TARGET_TEMP,
                step=1,
                min_value=MIN_TEMP,
                max_value=MAX_TEMP,
                # The original flow only stepped while the AC was powered on.
                require_prop=PROP_POWER,
            ),
            ViomiButtonDescription(
                key="temp_down",
                name="调低温度",
                step_prop=PROP_TARGET_TEMP,
                step=-1,
                min_value=MIN_TEMP,
                max_value=MAX_TEMP,
                require_prop=PROP_POWER,
            ),
        )
