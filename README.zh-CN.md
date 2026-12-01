# ha-viomi-cn

[English](README.md) | **简体中文**

Home Assistant 自定义集成：把**云米（Viomi）**家电接入 Home Assistant。

> 非官方集成，通过云米云服务的 RPC 接口工作，与云米官方无关。

## 为什么做这个

云米设备（空调、晾衣架、管线机等）使用米家风格的 MIoT 属性模型，但走的是
**云米自有云**（`app-home.viomi.com.cn`），不在小米 MIoT 云上，因此
`xiaomi_home` / `xiaomi_miot` 等集成无法直接控制它们。

截至目前，**没有其他开源项目**能把云米空调接入 Home Assistant——现存的云米项目
只覆盖扫地机、洗衣机和电水壶。

## 特性

- 账号级登录（**短信验证码** 或 **手机号 + 密码**）
- 会话 token 自动保活与失效自愈
- 多设备管理：一个账号条目下可挂任意多台设备
- 空调的完整 `climate` 实体，以及开关、选择、传感器、二进制传感器、按钮等辅助实体
- **可插拔的设备组件**：新增设备类型只需在 `devices/` 放一个文件
- **自定义实体**：在界面里把任意 `(siid, piid)` 接成传感器/开关/选择/按钮，无需写代码

## 安装

### 方式一：HACS 自定义仓库

1. HACS → 集成 → 右上角 `⋮` → 自定义仓库
2. 填本仓库 URL，类别选 `Integration`
3. 安装后重启 Home Assistant

### 方式二：手动安装

把 `custom_components/ha_viomi_cn` 整个目录复制到 HA 配置目录：

```
<config>/custom_components/ha_viomi_cn/
```

然后重启 Home Assistant。

## 配置

设置 → 设备与服务 → 添加集成 → 搜索 **Viomi CN**。

支持两种登录方式：

| 方式 | 说明 |
| --- | --- |
| 短信验证码 | 先提交一次获取验证码，填入后再提交即可登录 |
| 手机号 + 密码 | 使用云米账号密码登录 |

登录后会列出账号下的**全部设备**，由你自由勾选要接入哪些；之后可随时在选项里
增删设备。

> **凭据存放位置**：token 保存在 Home Assistant 的配置条目（`config_entries`）
> 中，属于 HA 的正常凭据存储，不会写进集成目录。

## 支持的设备

每台设备由一个**设备组件（profile）** 驱动，组件决定这台设备生成哪些实体。

| 组件 | 覆盖设备 | 状态 |
| --- | --- | --- |
| `云米空调` | `viomi.aircondition.*`、`viot.aircondition.*` | 完整支持 |
| `通用设备` | 其他所有设备 | 通过自定义实体手动接入 |

**云米空调**提供：开关机、制冷/制热/除湿/送风/自动、目标温度（16–31 ℃，
0.5 ℃ 步进）、风速档位、上下/左右扫风、节能、睡眠、AI 智能、自清洁、灯光、
语音开关、新风功能、室内温度。

**通用设备**不预设实体，但可以在选项里用 JSON 为它声明实体，例如把晾衣架、
净水器的某个属性接成传感器或开关——**无需改代码**：

```json
{
  "1000000000": [
    {"platform": "sensor", "name": "电量", "prop": [4, 1],
     "device_class": "battery", "unit_of_measurement": "%"},
    {"platform": "switch", "name": "童锁", "prop": [5, 1]}
  ]
}
```

支持 `sensor`、`binary_sensor`、`switch`、`select`、`button`，`prop` 为
`[siid, piid]`。

## 扩展新设备（欢迎 PR）

平台层完全由描述驱动，因此新增设备类型只需在
`custom_components/ha_viomi_cn/devices/` 下**新建一个文件**：

```python
from ..device_profile import ViomiDeviceProfile, register_profile
from ..entity_descriptions import ViomiSensorDescription, ViomiSwitchDescription


@register_profile
class AirerProfile(ViomiDeviceProfile):
    device_type = "airer"
    display_name = "云米晾衣架"
    models = ("viomi.airer.",)

    def sensors(self):
        return [ViomiSensorDescription(key="status", name="状态", prop=(2, 1))]

    def switches(self):
        return [ViomiSwitchDescription(key="light", name="照明", prop=(3, 1))]
```

重启后该设备就会显示为「云米晾衣架」，轮询属性和实体自动生成。完整约定见
[ARCHITECTURE.md](ARCHITECTURE.md)。

## 工作原理

```
HA 集成  ──HTTP──>  app-home.viomi.com.cn/api/device/open-api/v1/inner/rpc
                        │
                        └─ MIoT 风格 get_properties / set_properties
                           按 (did, siid, piid) 寻址
```

- 轮询间隔默认 **30 秒**
- token 每 **6 小时**做一次 `loginRefresh` 保活
- token 失效时先尝试刷新，失败则用保存的凭据重新登录

## 调试

设置 → 设备与服务 → Viomi CN → 启用调试日志，或在 `configuration.yaml` 中：

```yaml
logger:
  default: warning
  logs:
    custom_components.ha_viomi_cn: debug
```

仓库内附带两个命令行工具（`custom_components/ha_viomi_cn/tools/`）：

- `viomi_cli.py` —— 独立于 HA 的登录 / RPC 工具，便于排查云端问题
- `extract_har.py` —— 从 HAR 抓包中提取请求，并自动**脱敏**

## 免责声明

- 使用**非公开**的云米云端接口，接口随时可能变更导致集成失效。
- 请仅用于自己的账号与设备。不要在 issue 中粘贴 token、手机号、设备 MAC、
  家庭 ID 等个人信息。
- 不提供任何担保，使用风险自负。

## License

MIT
