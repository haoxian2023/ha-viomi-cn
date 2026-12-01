# Viomi CN (云米家电)

把**云米（Viomi）**设备接入 Home Assistant 的自定义集成。
A Home Assistant custom integration for **Viomi (云米)** appliances.

> 非官方集成，使用云米云端接口。Unofficial, uses Viomi's cloud API.

## 支持的设备

| 组件 Profile | 覆盖设备 Covers |
| --- | --- |
| 云米空调 Air conditioner | `viomi.aircondition.*`、`viot.aircondition.*` |
| 通用设备 Generic | 其他设备，通过自定义实体接入 via custom entities |

**空调**：开关、制冷/制热/除湿/送风/自动、16–31 ℃ 目标温度、五档风速、上下/左右扫风、
节能、睡眠、AI 智能、自清洁、灯光、语音、新风、室内温度。

**Air conditioner**: power, modes, 16–31 ℃ target, 5 fan speeds, both swing axes,
eco, sleep, AI, self-clean, light, voice, fresh air, room temperature.

## 三种扩展方式

1. **零代码** —— 任何设备都能用自定义实体接入：在选项里按 `[siid, piid]` 用 JSON
   声明 sensor / switch / select / button。
2. **一个文件** —— 在 `devices/` 下新增一个设备组件模块，平台代码无需改动。
3. **复杂设备** —— 声明 `ViomiClimateSpec` 等复合规格。

## 安装

HACS → 集成 → 自定义仓库，添加
`https://github.com/haoxian2023/ha-viomi-cn`，类别选 `Integration`，安装后重启。

需 Home Assistant **2024.6.0+**。

## 登录

账号级登录：**短信验证码** 或 **手机号 + 密码**。登录后列出账号下全部设备，
自由勾选要接入哪些。token 自动保活，失效时自愈重登。

详见 [README.zh-CN.md](README.zh-CN.md) / [README.md](README.md)。