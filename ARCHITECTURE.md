# 架构说明

本文档说明 `ha_viomi_cn` 的组件化结构，以及如何通过 PR 增加对新设备的支持。

## 分层

```
custom_components/ha_viomi_cn/
├── __init__.py            装配层：解析配置、选组件、建 coordinator
├── device_profile.py      设备组件注册表 + 基类（PR 扩展的核心）
├── entity_descriptions.py 实体描述（frozen dataclass），组件与自定义实体共用
├── coordinator.py         轮询层：只问组件"要拉哪些属性"，与设备类型无关
├── api.py                 云米云端 HTTP / RPC 封装
├── account.py             账号 token 保活与自愈
├── entity.py              实体基类
├── climate.py             ┐
├── sensor.py              │
├── switch.py              │ 平台层：把"描述"变成 HA 实体
├── select.py              │ 完全由描述驱动，新增设备类型无需改动
├── binary_sensor.py       │
├── button.py              ┘
├── config_flow.py         登录 → 探测全部设备 → 自由勾选
└── devices/               ← 每种设备一个模块，自动发现
    ├── air_conditioner.py 云米空调（内置，参考实现）
    └── generic.py         通用设备（兜底 + 自定义实体入口）
```

关键点：**平台层不认识任何具体设备**。`climate.py` 不认识空调，它只认识
`ViomiClimateSpec`；`switch.py` 不认识"节能模式"，它只认识
`ViomiSwitchDescription`。所以增加设备类型时，平台层一行都不用改。

## 三层扩展方式

### 方式一：用户零代码接入（自定义实体）

登录后任何设备都会被列出。未被专门支持的设备由 `generic` 组件接管，
用户可在**选项 → 自定义实体**里用 JSON 声明实体：

```json
{
  "1000000000": [
    {"platform": "sensor",  "name": "电量", "prop": [4, 1],
     "device_class": "battery", "unit_of_measurement": "%"},
    {"platform": "switch",  "name": "童锁", "prop": [5, 1]},
    {"platform": "select",  "name": "模式", "prop": [2, 2],
     "options": {"0": "关闭", "1": "自动"}},
    {"platform": "button",  "name": "重置滤芯", "set_props": {"8,1": true}},
    {"platform": "button",  "name": "温度+", "step_prop": [2, 4],
     "step_size": 1, "min_value": 16, "max_value": 31}
  ]
}
```

`prop` 为 `[siid, piid]`。支持的 platform：`sensor`、`binary_sensor`、
`switch`、`select`、`button`。

### 方式二：写一个纯声明式组件（推荐给 PR）

在 `devices/` 下新建一个模块即可，无需改动任何其他文件：

```python
# devices/airer.py
from ..device_profile import ViomiDeviceProfile, register_profile
from ..entity_descriptions import (
    ViomiSensorDescription, ViomiSwitchDescription, ViomiButtonDescription,
)


@register_profile
class AirerProfile(ViomiDeviceProfile):
    device_type = "airer"
    display_name = "云米晾衣架"
    models = ("viomi.airer.",)          # 模型前缀匹配
    product_types = ("airer",)           # 或按 productTypeName 匹配

    def sensors(self):
        return [
            ViomiSensorDescription(key="status", name="状态", prop=(2, 1)),
            ViomiSensorDescription(key="height", name="高度", prop=(2, 2),
                                   unit_of_measurement="cm"),
        ]

    def switches(self):
        return [
            ViomiSwitchDescription(key="light", name="照明", prop=(3, 1)),
        ]

    def buttons(self):
        return [
            ViomiButtonDescription(key="up", name="上升", prop=(2, 3),
                                   set_props={(2, 3): True}),
            ViomiButtonDescription(key="down", name="下降", prop=(2, 4),
                                   set_props={(2, 4): True}),
        ]
```

保存后重启即生效：

- 属性轮询列表会**自动**从这些描述里推导，不用手写 `poll_props`；
- 配置流程里该设备的组件名会显示为"云米晾衣架"；
- 所有平台（sensor / switch / button）自动生成对应实体。

### 方式三：需要复杂状态机（如空调）

若设备需要把多个属性组合成一个复合实体（例如 climate），声明
`climate_specs()` 返回一个 `ViomiClimateSpec`：

```python
from ..entity_descriptions import ViomiClimateSpec

def climate_specs(self):
    return (ViomiClimateSpec(
        power=(2, 1), mode=(2, 2), target_temp=(2, 4),
        current_temp=(2, 3), fan_speed=(3, 2),
        hvac_map={1: "auto", 2: "cool", 3: "heat", 4: "dry", 5: "fan_only"},
        fan_map={0: "自动", 1: "低速", 2: "中速", 3: "高速"},
        min_temp=16, max_temp=31, temp_step=0.5,
    ),)
```

参考 `devices/air_conditioner.py`，它同时演示了扫风、派生属性
（`extra_on`）和受电源状态约束的按钮（`require_prop`）。

## 组件匹配规则

1. `models` 里**最长前缀**匹配优先（便于具体型号覆盖通用型号）；
2. 其次按 `product_types` 精确匹配 `productTypeName`；
3. 都不匹配则落到 `fallback = True` 的组件（即 `generic`）。

## 实体描述字段速查

| 描述类 | 关键字段 |
| --- | --- |
| `ViomiSensorDescription` | `prop`、`device_class`、`unit_of_measurement`、`state_class` |
| `ViomiBinarySensorDescription` | `prop`、`device_class` |
| `ViomiSwitchDescription` | `prop`、`on_value`、`off_value`、`extra_on` |
| `ViomiSelectDescription` | `prop`、`options_map`、`extra_on`（函数，派生伴随属性）|
| `ViomiButtonDescription` | `set_props` 或 `step_prop` + `step`/`min_value`/`max_value`、`require_prop` |

公共字段：`key`（唯一 ID 后缀）、`name`、`icon`、
`entity_registry_enabled_default`、`value_fn`（读取时的值变换）。

## 注意事项

- **`key` 必须在同一设备内唯一**，它会拼进 `unique_id`；重复会导致实体冲突。
- 内置组件（有专门 profile 的设备）**不接受**自定义实体，避免与组件自身
  实体 `unique_id` 撞车；自定义实体只对 `generic` 设备生效。
- 轮询列表来自描述，别把只读属性写进 `set_props`。
- 新增组件请同时补 `strings.json` 里的组件名（可选）和 README 支持列表。
