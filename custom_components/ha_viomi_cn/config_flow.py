"""Config flow for the Viomi Air Conditioner integration.

Password-based login: the user provides the mobile number and account
password. The integration logs in against ``withPwd.json``
(account=<plaintext mobile>&pwd=<md5(password)>, verified against the live
backend), then lists the account's air conditioners and lets the user pick
*which of them* to import - any subset, including just one.

One config entry = one account. The password is stored on the entry (same
practice as most credential integrations) so token expiry can self-heal
transparently: keep-alive -> loginRefresh -> password re-login, and only a
password change forces a manual re-auth. The device selection can be changed
later through the options flow.
"""
from __future__ import annotations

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
    filter_airconditioners,
)
from .const import (
    CONF_API_URL,
    CONF_DEVICES,
    CONF_MOBILE,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USER_ID,
    DEFAULT_API_URL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _device_options(devices: list[dict[str, Any]]) -> dict[str, str]:
    """{did: label} for the multi-select UI."""
    return {
        dev["did"]: f"{dev['name']} ({dev['model']}){' [离线]' if not dev['online'] else ''}"
        for dev in devices
    }


def _selected_to_map(
    selected: list[str], devices: list[dict[str, Any]]
) -> dict[str, dict[str, str]]:
    """Turn the list of selected dids into the persisted {did: {name, model}} map."""
    by_did = {dev["did"]: dev for dev in devices}
    return {
        did: {"name": by_did[did].get("name", ""), "model": by_did[did].get("model", "")}
        for did in selected
        if did in by_did
    }


async def _login(mobile: str, password: str) -> dict[str, Any]:
    """Shared login helper: returns {token, user_id, devices}."""
    session = aiohttp.ClientSession()
    try:
        info = await async_login_with_password(session, mobile, password)
        devices = filter_airconditioners(await async_fetch_devices(session, info["token"]))
    finally:
        await session.close()
    info["devices"] = devices
    return info


class ViomiAirconConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Viomi Air Conditioner."""

    VERSION = 4

    def __init__(self) -> None:
        self._mobile: str | None = None
        self._password: str | None = None
        self._api_url: str = DEFAULT_API_URL
        self._login_info: dict[str, Any] | None = None
        self._reauth_entry: config_entries.ConfigEntry | None = None

    # -- initial step: mobile + password ------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            mobile = user_input[CONF_MOBILE].strip()
            password = user_input[CONF_PASSWORD]
            self._api_url = user_input.get(CONF_API_URL, DEFAULT_API_URL)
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
                if self._reauth_entry is not None:
                    return await self._async_finish_reauth()
                if not self._login_info["devices"]:
                    errors["base"] = "no_aircon"
                else:
                    return await self.async_step_device()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOBILE): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Optional(CONF_API_URL, default=DEFAULT_API_URL): str,
                }
            ),
            errors=errors,
        )

    # -- second step: pick which air conditioners to import ------------------

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        info = self._login_info or {}
        devices: list[dict[str, Any]] = info.get("devices") or []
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
                    options={CONF_DEVICES: _selected_to_map(selected, devices)},
                )

        return self.async_show_form(
            step_id="device",
            data_schema=_device_select_schema(devices, []),
            errors=errors,
            description_placeholders={"count": str(len(devices))},
        )

    # -- re-auth -------------------------------------------------------------
    # Triggered by ConfigEntryAuthFailed. First try the stored password
    # silently; if that works the user never sees anything (the abort happens
    # before any form is shown). Only a wrong/changed password shows the form.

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

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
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
        """Persist the renewed token and keep the existing device selection."""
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
        """Get the options flow for this handler."""
        return ViomiOptionsFlow()


class ViomiOptionsFlow(config_entries.OptionsFlow):
    """Change which air conditioners of the account are imported."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        entry = self.config_entry
        errors: dict[str, str] = {}
        current: dict[str, dict] = dict(
            entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or {}
        )

        devices = self._current_as_devices(current)
        if user_input is None:
            # Live-fetch the account's AC list so newly bound devices show up.
            try:
                session = aiohttp.ClientSession()
                try:
                    devices = filter_airconditioners(
                        await async_fetch_devices(session, entry.data[CONF_TOKEN])
                    )
                finally:
                    await session.close()
            except (ViomiAuthError, ViomiApiError, aiohttp.ClientError) as err:
                _LOGGER.warning("Options flow device fetch failed, using stored list: %s", err)
                errors["base"] = "device_fetch_failed"
            if not devices and not current:
                return self.async_abort(reason="no_aircon")

        if user_input is not None:
            selected: list[str] = list(user_input.get(CONF_DEVICES) or [])
            if not selected:
                errors["base"] = "no_device_selected"
            else:
                return self.async_create_entry(
                    data={CONF_DEVICES: _selected_to_map(selected, devices)}
                )

        return self.async_show_form(
            step_id="init",
            data_schema=_device_select_schema(devices, [str(did) for did in current]),
            errors=errors,
            description_placeholders={"count": str(len(devices))},
        )

    @staticmethod
    def _current_as_devices(current: dict[str, dict]) -> list[dict[str, Any]]:
        """Rebuild the fetch-devices shape from the stored selection map."""
        return [
            {"did": str(did), "name": info.get("name", str(did)),
             "model": info.get("model", ""), "online": True}
            for did, info in current.items()
        ]


# -- schema helpers -----------------------------------------------------------


@callback
def _device_select_schema(
    devices: list[dict[str, Any]], prefill: list[str]
) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_DEVICES, default=prefill): cv.multi_select(
                _device_options(devices)
            )
        }
    )
