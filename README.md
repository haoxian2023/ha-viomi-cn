# ha-viomi-cn

**English** | [简体中文](README.zh-CN.md)

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![HACS](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![Release](https://img.shields.io/github/v/release/haoxian2023/ha-viomi-cn)](https://github.com/haoxian2023/ha-viomi-cn/releases)
[![hassfest](https://img.shields.io/badge/hassfest-validated-brightgreen.svg)](https://developers.home-assistant.io/blog/2020/04/16/hassfest/)

Home Assistant custom integration that brings **Viomi (云米)** appliances into Home Assistant.

> Unofficial integration. It talks to Viomi's cloud RPC endpoint and is not affiliated with Viomi.

[![Open your Home Assistant instance and open a repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=haoxian2023&repository=ha-viomi-cn&category=integration)

## Why this exists

Viomi devices (air conditioners, airers, water dispensers, …) use a Mijia-style MIoT
property model, but they live on **Viomi's own cloud** (`app-home.viomi.com.cn`) rather
than Xiaomi's MIoT cloud — so `xiaomi_home` / `xiaomi_miot` cannot drive them.

As of writing, there is **no other open-source project** that puts Viomi air conditioners
into Home Assistant. The existing Viomi projects only cover robot vacuums, washing
machines and kettles.

## Features

- Account-level login (SMS code **or** mobile number + password)
- Automatic session token keep-alive and self-healing re-login
- Multi-device: one account entry holds as many devices as you like
- Full `climate` entity for Viomi air conditioners, plus supporting
  switch / select / sensor / binary_sensor / button entities
- **Pluggable device profiles** — add a device type by dropping one file in `devices/`
- **Custom entities** — expose any `(siid, piid)` as a sensor/switch/select/button
  from the UI, without writing Python

## Installation

### HACS

This repository is not yet listed in the HACS default store, so add it as a
**custom repository**:

1. HACS → Integrations → `⋮` (top right) → **Custom repositories**
2. Repository: `https://github.com/haoxian2023/ha-viomi-cn`
3. Category: **Integration**
4. Search for **Viomi CN** in HACS and install it
5. Restart Home Assistant

Or use the button above to jump straight to the HACS repository dialog.

### Manual

Copy the `custom_components/ha_viomi_cn` directory into your HA config directory:

```
<config>/custom_components/ha_viomi_cn/
```

Then restart Home Assistant.

> Requires Home Assistant **2024.6.0** or newer.

## Configuration

Settings → Devices & Services → Add Integration → search **Viomi CN**.

Two login methods:

| Method | Notes |
| --- | --- |
| SMS code | Submit once to receive a code, fill it in and submit again |
| Mobile + password | Uses your Viomi account password |

After signing in, **every device on the account is listed** and you pick which ones to
import. You can change the selection later from the integration's options.

> **Where credentials live**: the token is stored in the Home Assistant config entry
> (`config_entries`), i.e. HA's normal credential storage. Nothing is written into the
> integration directory.

## Supported devices

Each device is driven by a **device profile**, which decides what entities it creates.

| Profile | Covers | Status |
| --- | --- | --- |
| `云米空调` (Air conditioner) | `viomi.aircondition.*`, `viot.aircondition.*` | Full support |
| `通用设备` (Generic) | Everything else | Via custom entities |

**Air conditioner** exposes: power, cool/heat/dry/fan/auto, target temperature
(16–31 ℃, 0.5 ℃ step), fan speed, vertical & horizontal swing, eco, sleep, AI mode,
self-clean, light, voice switch, fresh air, room temperature.

**Generic** declares no entities by itself, but you can wire up any property with JSON
in the options — no code changes needed:

```json
{
  "1000000000": [
    {"platform": "sensor", "name": "Battery", "prop": [4, 1],
     "device_class": "battery", "unit_of_measurement": "%"},
    {"platform": "switch", "name": "Child lock", "prop": [5, 1]}
  ]
}
```

Supported platforms: `sensor`, `binary_sensor`, `switch`, `select`, `button`.
`prop` is `[siid, piid]`.

## Adding a new device (PRs welcome)

Because the platforms are description-driven, supporting a new device type means adding
**one file** under `custom_components/ha_viomi_cn/devices/`:

```python
from ..device_profile import ViomiDeviceProfile, register_profile
from ..entity_descriptions import ViomiSensorDescription, ViomiSwitchDescription


@register_profile
class AirerProfile(ViomiDeviceProfile):
    device_type = "airer"
    display_name = "Viomi Airer"
    models = ("viomi.airer.",)

    def sensors(self):
        return [ViomiSensorDescription(key="status", name="Status", prop=(2, 1))]

    def switches(self):
        return [ViomiSwitchDescription(key="light", name="Light", prop=(3, 1))]
```

Restart and the device shows up as "Viomi Airer", with polling properties and entities
generated automatically. See [ARCHITECTURE.md](ARCHITECTURE.md) for the full contract.

## How it works

```
HA integration  ──HTTP──>  app-home.viomi.com.cn/api/device/open-api/v1/inner/rpc
                                │
                                └─ MIoT-style get_properties / set_properties
                                   addressed by (did, siid, piid)
```

- Poll interval: **30 s** by default
- Token keep-alive via `loginRefresh` every **6 hours**
- On token expiry: refresh first, then fall back to a stored-credential re-login

## Debugging

Settings → Devices & Services → Viomi CN → Enable debug logging, or in
`configuration.yaml`:

```yaml
logger:
  default: warning
  logs:
    custom_components.ha_viomi_cn: debug
```

Two CLI helpers ship in `custom_components/ha_viomi_cn/tools/`:

- `viomi_cli.py` — standalone login / RPC tool for troubleshooting the cloud side
- `extract_har.py` — pull requests out of a HAR capture and **sanitise** them

## Project status

- Versioning follows the `vMAJOR.MINOR.PATCH` tags published under
  [Releases](https://github.com/haoxian2023/ha-viomi-cn/releases).
- HACS inclusion checklist is satisfied (brand assets, `hacs.json`, `manifest.json`,
  license, topics, releases). Listing in the HACS **default** store additionally needs
  a pull request to [hacs/default](https://github.com/hacs/default).

## Contributing

Issues and pull requests are welcome. Two things make a PR much easier to review:

1. **New device type** — one module under `devices/`, no platform changes.
2. **New property** — extend the existing profile's description list.

Never paste tokens, phone numbers, device MACs or family IDs into an issue.

## Disclaimer

- Uses an **undocumented** Viomi cloud API; it may break at any time.
- For your own account and devices only.
- No warranty. Use at your own risk.

## License

MIT