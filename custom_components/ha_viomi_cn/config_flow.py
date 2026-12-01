"""Config flow for the Viomi (云米) integration.

Flow shape:

1. ``user``    — mobile + password. Any device type is accepted; the account's
                 *whole* device list is fetched, not just air conditioners.
2. ``device``  — every discovered device is listed with the profile that will
                 drive it, and the user picks which ones to import.

The options flow can later change the selection and declare **custom
entities** (a raw ``(siid, piid)`` exposed as sensor/switch/select/button),
which is how a device class without a dedicated profile still gets useful
entities without writing Python.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import config_validation as cv

from .api import (
    ViomiApiError,
    ViomiAuthError,
    async_fetch_devices,
    async_login_with_password,
    async_login_with_sms,
    async_send_sms_code,
)
from .const import (
    CONF_API_URL,
    CONF_CUSTOM_ENTITIES,
    CONF_DEVICES,
    CONF_LOGIN_METHOD,
    CONF_MOBILE,
    CONF_PASSWORD,
    CONF_SMS_CODE,
    CONF_TOKEN,
    CONF_USER_ID,
    DEFAULT_API_URL,
    DOMAIN,
)
from .device_profile import ViomiDeviceInfo, resolve_profile, supported_device_types

_LOGGER = logging.getLogger(__name__)

LOGIN_PASSWORD = "password"
LOGIN_SMS = "sms"


# --- helpers -----------------------------------------------------------------


def _profile_label(device: ViomiDeviceInfo) -> str:
    """Which profile will handle this device (best effort, never raises)."""
    try:
        return resolve_profile(device).display_name or "通用设备"
    except Exception:  # noqa: BLE001 - purely cosmetic in the UI
        return "未知"


def _device_options(devices: list[ViomiDeviceInfo]) -> dict[str, str]:
    """{did: label} for the multi-select UI."""
    options: dict[str, str] = {}
    for device in devices:
        status = "" if device.online else " · 离线"
        options[device.did] = (
            f"{device.name or device.did} "
            f"[{_profile_label(device)}]{status}"
        )
    return options


def _selected_to_map(
    selected: list[str], devices: list[ViomiDeviceInfo]
) -> dict[str, dict[str, Any]]:
    """Turn the list of selected dids into the persisted device map."""
    by_did = {device.did: device for device in devices}
    return {
        did: {
            "name": by_did[did].name,
            "model": by_did[did].model,
            "product_type": by_did[did].product_type,
            "online": by_did[did].online,
        }
        for did in selected
        if did in by_did
    }


async def _login(mobile: str, password: str) -> dict[str, Any]:
    """Shared login helper: returns {token, user_id, devices}."""
    session = aiohttp.ClientSession()
    try:
        info = await async_login_with_password(session, mobile, password)
        raw = await async_fetch_devices(session, info["token"])
    finally:
        await session.close()
    info["devices"] = [ViomiDeviceInfo.from_api(dev) for dev in raw]
    return info


@callback
def _device_select_schema(
    devices: list[ViomiDeviceInfo], prefill: list[str]
) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_DEVICES, default=prefill): cv.multi_select(
                _device_options(devices)
            )
        }
    )


def _parse_custom_entities(raw: str) -> dict[str, list[dict[str, Any]]]:
    """Parse the JSON custom-entity field into ``{did: [entity, ...]}``.

    Accepted shape::

        {
          "1000000000": [
            {"platform": "sensor", "name": "电量", "prop": [4, 1],
             "device_class": "battery", "unit_of_measurement": "%"},
            {"platform": "switch", "name": "童锁", "prop": [5, 1]},
            {"platform": "select", "name": "模式", "prop": [2, 2],
             "options": {"0": "关闭", "1": "自动"}},
            {"platform": "button", "name": "重置滤芯", "set_props": {"8,1": true}}
          ]
        }
    """
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except ValueError as err:
        raise ValueError(f"JSON 解析失败：{err}") from err
    if not isinstance(data, dict):
        raise ValueError("自定义实体必须是 {\"设备ID\": [ ... ]} 形式的对象")
    parsed: dict[str, list[dict[str, Any]]] = {}
    for did, items in data.items():
        if not isinstance(items, list):
            raise ValueError(f"设备 {did} 的自定义实体必须是数组")
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError(f"设备 {did} 的第 {index + 1} 项必须是对象")
            if "platform" not in item or "name" not in item:
                raise ValueError(
                    f"设备 {did} 的第 {index + 1} 项缺少 platform 或 name"
                )
        parsed[str(did)] = items
    return parsed


def _custom_entities_to_text(raw: dict[str, list[dict[str, Any]]]) -> str:
    """Render the stored custom entities back into the editable text field."""
    if not raw:
        return ""
    return json.dumps(raw, ensure_ascii=False, indent=2)


async def _send_sms(mobile: str) -> None:
    """Ask the Viomi backend to text a login code to *mobile*."""
    session = aiohttp.ClientSession()
    try:
        await async_send_sms_code(session, mobile)
    finally:
        await session.close()


async def _login_with_sms(mobile: str, code: str) -> dict[str, Any]:
    """Exchange an SMS code for a token, then fetch the device list."""
    session = aiohttp.ClientSession()
    try:
        token = await async_login_with_sms(session, mobile, code)
        raw = await async_fetch_devices(session, token)
    finally:
        await session.close()
    return {
        "token": token,
        "user_id": "",
        "devices": [ViomiDeviceInfo.from_api(dev) for dev in raw],
    }


# --- config flow -------------------------------------------------------------


class ViomiConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the Viomi integration."""

    VERSION = 5

    def __init__(self) -> None:
        self._mobile: str | None = None
        self._password: str | None = None
        self._api_url: str = DEFAULT_API_URL
        self._login_info: dict[str, Any] | None = None
        self._reauth_entry: config_entries.ConfigEntry | None = None
        self._login_method: str = LOGIN_PASSWORD

    # -- step 1: choose login method ----------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Pick how to authenticate: password or SMS code."""
        if user_input is not None:
            method = user_input.get(CONF_LOGIN_METHOD, LOGIN_PASSWORD)
            self._api_url = user_input.get(CONF_API_URL, DEFAULT_API_URL)
            if method == LOGIN_SMS:
                return await self.async_step_sms()
            return await self.async_step_password()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_LOGIN_METHOD, default=LOGIN_PASSWORD
                    ): vol.In({LOGIN_PASSWORD: "手机号 + 密码", LOGIN_SMS: "短信验证码"}),
                    vol.Optional(CONF_API_URL, default=DEFAULT_API_URL): str,
                }
            ),
        )

    # -- password login ------------------------------------------------------

    async def async_step_password(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = user_input[CONF_MOBILE].strip()
            password = user_input[CONF_PASSWORD]
            try:
                self._login_info = await _login(mobile, password)
            except ViomiAuthError as err:
                _LOGGER.warning("Viomi password login failed: %s", err)
                message = str(err)
                errors["base"] = (
                    "invalid_credentials"
                    if ("915" in message or "密码" in message or "账号" in message)
                    else "login_failed"
                )
            except aiohttp.ClientError:
                errors["base"] = "cannot_connect"
            else:
                self._mobile = mobile
                self._password = password
                self._login_method = LOGIN_PASSWORD
                if self._reauth_entry is not None:
                    return await self._async_finish_reauth()
                if not self._login_info["devices"]:
                    errors["base"] = "no_devices"
                else:
                    return await self.async_step_device()

        return self.async_show_form(
            step_id="password",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOBILE): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    # -- SMS code login ------------------------------------------------------

    async def async_step_sms(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Request an SMS code, then exchange it for a token."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            mobile = user_input[CONF_MOBILE].strip()
            self._mobile = mobile

            if user_input.get(CONF_SMS_CODE):
                # Second pass: the user pasted the code they received.
                try:
                    self._login_info = await _login_with_sms(
                        mobile, user_input[CONF_SMS_CODE].strip()
                    )
                except ViomiAuthError as err:
                    _LOGGER.warning("Viomi SMS login failed: %s", err)
                    errors["base"] = "invalid_sms_code"
                except aiohttp.ClientError:
                    errors["base"] = "cannot_connect"
                else:
                    self._password = None
                    self._login_method = LOGIN_SMS
                    if self._reauth_entry is not None:
                        return await self._async_finish_reauth()
                    if not self._login_info["devices"]:
                        errors["base"] = "no_devices"
                    else:
                        return await self.async_step_device()
            else:
                # First pass: send the code and ask for it.
                try:
                    await _send_sms(mobile)
                except ViomiApiError as err:
                    _LOGGER.warning("Viomi SMS send failed: %s", err)
                    errors["base"] = "sms_send_failed"
                except aiohttp.ClientError:
                    errors["base"] = "cannot_connect"
                else:
                    placeholders["mobile"] = mobile

        return self.async_show_form(
            step_id="sms",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOBILE, default=self._mobile or ""): str,
                    vol.Optional(CONF_SMS_CODE, default=""): str,
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    # -- step 2: pick which devices to import -------------------------------

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        info = self._login_info or {}
        devices: list[ViomiDeviceInfo] = info.get("devices") or []
        if user_input is not None:
            selected: list[str] = list(user_input.get(CONF_DEVICES) or [])
            if not selected:
                errors["base"] = "no_device_selected"
            else:
                await self.async_set_unique_id(
                    f"account_{info.get('user_id') or self._mobile}"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"云米账号 {self._mobile or info.get('user_id')}",
                    data={
                        CONF_MOBILE: self._mobile,
                        CONF_PASSWORD: self._password,
                        CONF_TOKEN: info["token"],
                        CONF_USER_ID: info.get("user_id", ""),
                        CONF_API_URL: self._api_url,
                    },
                    options={
                        CONF_DEVICES: _selected_to_map(selected, devices),
                        CONF_CUSTOM_ENTITIES: {},
                    },
                )

        return self.async_show_form(
            step_id="device",
            data_schema=_device_select_schema(devices, []),
            errors=errors,
            description_placeholders={
                "count": str(len(devices)),
                "profiles": "、".join(
                    name for _, name in supported_device_types()
                ),
            },
        )

    # -- re-auth ------------------------------------------------------------
    # Triggered by ConfigEntryAuthFailed. First try the stored password
    # silently; only a wrong/changed password shows the form.

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        entry_id = self.context.get("entry_id")
        self._reauth_entry = (
            self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        )
        mobile = entry_data.get(CONF_MOBILE)
        password = entry_data.get(CONF_PASSWORD)
        if mobile and password:
            try:
                self._login_info = await _login(mobile, password)
            except (ViomiAuthError, ViomiApiError, aiohttp.ClientError) as err:
                _LOGGER.info("Silent re-auth with stored password failed: %s", err)
            else:
                return await self._async_finish_reauth()
        self._mobile = mobile
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            try:
                self._login_info = await _login(self._mobile or "", password)
            except ViomiAuthError:
                errors["base"] = "invalid_credentials"
            except aiohttp.ClientError:
                errors["base"] = "cannot_connect"
            else:
                self._password = password
                return await self._async_finish_reauth()

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            errors=errors,
            description_placeholders={"mobile": self._mobile or ""},
        )

    async def _async_finish_reauth(self) -> FlowResult:
        """Persist the renewed token and keep the existing selection."""
        entry = self._reauth_entry
        assert entry is not None
        info = self._login_info or {}
        data = {
            **entry.data,
            CONF_TOKEN: info["token"],
            CONF_USER_ID: info.get("user_id") or entry.data.get(CONF_USER_ID, ""),
        }
        if self._password:
            data[CONF_PASSWORD] = self._password
        self.hass.config_entries.async_update_entry(entry, data=data)
        await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_abort(reason="reauth_successful")

    # -- options flow hook ---------------------------------------------------

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> "ViomiOptionsFlow":
        return ViomiOptionsFlow()


# --- options flow ------------------------------------------------------------


class ViomiOptionsFlow(config_entries.OptionsFlow):
    """Change which devices are imported and declare custom entities."""

    def __init__(self) -> None:
        self._devices: list[ViomiDeviceInfo] = []
        self._fetch_error = False

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        entry = self.config_entry
        errors: dict[str, str] = {}
        current: dict[str, dict] = dict(
            entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or {}
        )
        current_custom = entry.options.get(CONF_CUSTOM_ENTITIES) or {}

        if not self._devices:
            # Live-fetch the account's full device list so newly bound devices
            # (of any type) show up.
            try:
                session = aiohttp.ClientSession()
                try:
                    raw = await async_fetch_devices(session, entry.data[CONF_TOKEN])
                finally:
                    await session.close()
                self._devices = [ViomiDeviceInfo.from_api(dev) for dev in raw]
            except (ViomiAuthError, ViomiApiError, aiohttp.ClientError) as err:
                _LOGGER.warning(
                    "Options flow device fetch failed, using stored list: %s", err
                )
                self._devices = self._current_as_devices(current)
                self._fetch_error = True
                errors["base"] = "device_fetch_failed"

        if not self._devices and not current:
            return self.async_abort(reason="no_devices")

        if user_input is not None:
            selected: list[str] = list(user_input.get(CONF_DEVICES) or [])
            if not selected:
                errors["base"] = "no_device_selected"
            else:
                try:
                    custom = _parse_custom_entities(
                        user_input.get(CONF_CUSTOM_ENTITIES) or ""
                    )
                except ValueError as err:
                    errors["base"] = "invalid_custom_entities"
                    errors["_detail"] = str(err)  # surfaced in the log only
                    _LOGGER.warning("自定义实体配置无效: %s", err)
                else:
                    # Drop custom entities for devices that are no longer kept.
                    custom = {did: v for did, v in custom.items() if did in selected}
                    return self.async_create_entry(
                        data={
                            CONF_DEVICES: _selected_to_map(selected, self._devices),
                            CONF_CUSTOM_ENTITIES: custom,
                        }
                    )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_DEVICES, default=[str(did) for did in current]
                    ): cv.multi_select(_device_options(self._devices)),
                    vol.Optional(
                        CONF_CUSTOM_ENTITIES,
                        default=_custom_entities_to_text(current_custom),
                    ): vol.All(str, vol.Length(max=20000)),
                }
            ),
            errors=errors,
            description_placeholders={
                "count": str(len(self._devices)),
                "profiles": "、".join(name for _, name in supported_device_types()),
            },
        )

    @staticmethod
    def _current_as_devices(current: dict[str, dict]) -> list[ViomiDeviceInfo]:
        """Rebuild the device-list shape from the stored selection map."""
        return [
            ViomiDeviceInfo(
                did=str(did),
                name=info.get("name", str(did)),
                model=info.get("model", ""),
                product_type=info.get("product_type", ""),
                online=bool(info.get("online", True)),
            )
            for did, info in current.items()
        ]
