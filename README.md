# ha-viomi-cn

Home Assistant 自定义集成：把**云米（Viomi）**家电接入 Home Assistant。

> 这是非官方集成，通过云米云服务的 RPC 接口工作，与云米官方无关。

## 背景

云米设备（空调、晾衣架、管线机等）使用米家风格的 MIoT 属性模型，但走的是
**云米自有云**（`app-home.viomi.com.cn`），不在小米 MIoT 云上，因此
`xiaomi_home` / `xiaomi_miot` 等集成无法直接控制它们。

本集成实现了：

- 账号级登录（短信验证码 或 手机号 + 密码）
- 会话 token 自动保活与失效自愈
- 多设备管理（一个账号条目下挂多台设备）
- 空调的完整 `climate` 实体，以及开关、选择、传感器、二进制传感器等辅助实体

## 安装

### 方式一：HACS 自定义仓库

1. HACS → 集成 → 右上角 `⋮` → 自定义仓库
2. 仓库地址填本仓库 URL，类别选 `Integration`
3. 安装后重启 Home Assistant

### 方式二：手动安装

把 `custom_components/ha_viomi_cn` 整个目录复制到你的 HA 配置目录下：

```
<config>/custom_components/ha_viomi_cn/
```

然后重启 Home Assistant。

## 配置

设置 → 设备与服务 → 添加集成 → 搜索 **Viomi CN**。

支持两种登录方式：

| 方式 | 说明 |
| --- | --- |
| 短信验证码 | 先发送验证码，再输入手机号 + 验证码 |
| 手机号 + 密码 | 使用云米账号密码登录 |

登录成功后，集成会拉取该账号下的设备列表，你可以在选项里选择要接入的设备。

> **凭据存放位置**：登录得到的 token 保存在 Home Assistant 的配置条目
> （`config_entries`）中，属于 HA 的正常凭据存储，不会被写进集成目录。

## 支持的设备

目前主要针对**云米空调**做了完整适配（`viomi.aircondition.*` / `viot.aircondition.*`）：

- 开关机、制冷 / 制热 / 除湿 / 送风 / 自动
- 目标温度（16–31 ℃，0.5 ℃ 步进）
- 风速档位（自动 / 静音 / 低速 / 中速 / 高速 / 超强）
- 上下扫风、左右扫风（含定格与扫风模式）
- 节能模式、睡眠模式、AI 智能、自清洁、灯光、语音开关
- 新风功能、室内温度

其他品类的设备（晾衣架、管线机等）在设备列表中可见，但实体支持程度有限，
欢迎提交 issue 或 PR 补充属性映射。

## 工作原理

```
HA 集成  ──HTTP──>  app-home.viomi.com.cn/api/device/open-api/v1/inner/rpc
                        │
                        └─ MIoT 风格 get_properties / set_properties
                           按 (did, siid, piid) 寻址
```

- 轮询间隔默认 **30 秒**
- token 每 **6 小时**做一次 `loginRefresh` 保活
- token 失效时自动尝试刷新，失败则用保存的凭据重新登录

## 调试

```bash
# 在 HA 中为单个集成开启调试日志
# 设置 → 设备与服务 → Viomi CN → 启用调试日志
```

或在 `configuration.yaml` 中：

```yaml
logger:
  default: warning
  logs:
    custom_components.ha_viomi_cn: debug
```

仓库内还附带了两个命令行小工具（`custom_components/ha_viomi_cn/tools/`）：

- `viomi_cli.py` —— 独立于 HA 的登录 / 收发命令工具，便于排查云端问题
- `extract_har.py` —— 从 HAR 抓包中提取请求，方便核对接口变化

## 免责声明

- 本项目使用**非公开**的云米云端接口，接口随时可能变更导致集成失效。
- 请仅用于自己的账号与设备。不要在 issue 中粘贴 token、手机号、设备 MAC、
  家庭 ID 等个人信息。
- 作者不对因使用本集成造成的任何损失负责。

## License

MIT
