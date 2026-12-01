"""Minimal client for the (unofficial) Viomi cloud RPC endpoint.

This is the same endpoint the original Node-RED flow called directly:
POST {api_url} with an `authorization_v1` header carrying the account
token captured from the Viomi app, using MIoT-style get_properties /
set_properties payloads addressed by (did, siid, piid).

Node-RED needed an explicit gzip-decode node because its http-request
node was configured to return raw binary. aiohttp decodes a gzip'd
response body transparently, so that step simply isn't needed here.

Auth automation (based on the Reqable captures of 2026-10-30):

* ``withPwd.json``                     -> password login (mobile + md5(pwd))
* ``multi/family/devices``             -> device list (only needs the token)
* ``loginRefresh.json?token=...``      -> session keep-alive / validity check

Password login findings (verified live):

* The app encrypts the account and password with a fixed-block cipher
  (16-byte deterministic blocks), but the server ALSO accepts
  ``account=<plaintext mobile>&pwd=<md5(password) hex>`` - verified against
  the real backend (code=100). The app's AES transport layer is obfuscation,
  not a requirement.
* ``sendLoginSmsCode`` is the only endpoint guarded by an RSA signature
  (X-Signature); password login has no such gate, which is why we use it.
* Do NOT send the ``VIOMI-RES-CRYPT: 1`` header - without it the server
  answers in plaintext JSON including the token; with it the result comes
  back as an encrypted hex blob we cannot decrypt.
"""
from __future__ import annotations

import hashlib
import logging
import re
import urllib.parse
from typing import Any

import aiohttp

from .const import (
    DEFAULT_API_URL,
    DEVICE_LIST_URL,
    LOGIN_REFRESH_URL,
    PASSWORD_LOGIN_URL,
    SEND_SMS_CODE_URL,
    SMS_APP_CHANNEL,
    SMS_LOGIN_URL,
    SMS_SOURCE_CHANNEL,
)

_LOGGER = logging.getLogger(__name__)

_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")

# Shared headers copied from the Viomi Home app capture.
_APP_BASE_HEADERS = {
    "User-Agent": "okhttp/4.9.0",
    "Accept-Encoding": "gzip",
    "appv": "5.29.2",
    "ver": "5.29.2",
    "language": "zh_CN",
    "timezone": "Asia/Shanghai",
    "region": "CN",
    "model": "Android",
    "package_name": "com.yunmi.water",
}


class ViomiApiError(Exception):
    """Raised when the Viomi API returns a non-success code or bad payload."""


class ViomiAuthError(ViomiApiError):
    """Raised when login / SMS / refresh business logic fails."""


class ViomiEncryptedResponseError(ViomiAuthError):
    """Raised when the login result still comes back as an encrypted blob."""


class ViomiClient:
    """Thin wrapper around the Viomi inner RPC endpoint."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        did: str,
        api_url: str = DEFAULT_API_URL,
    ) -> None:
        self._session = session
        self._token = token
        self._did = did
        self._api_url = api_url

    @property
    def token(self) -> str:
        """Current authorization token (updated in place on keep-alive)."""
        return self._token

    def set_token(self, token: str) -> None:
        """Swap the token after a successful loginRefresh."""
        self._token = token

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": "okhttp/4.9.0",
            "Connection": "Keep-Alive",
            "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
            "authorization_v1": self._token,
        }

    async def _call(self, method: str, params: list[dict[str, Any]]) -> dict[str, Any]:
        body = {"method": method, "id": "1", "params": params}
        status = None
        data = None
        try:
            async with self._session.post(
                self._api_url,
                json=body,
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                status = resp.status
                try:
                    data = await resp.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError):
                    data = None
        except aiohttp.ClientError as err:
            raise ViomiApiError(f"HTTP error calling Viomi API: {err}") from err

        if data is None:
            raise ViomiApiError(
                f"Viomi API returned non-JSON response (HTTP {status})"
            )

        code = data.get("code")
        if str(code) != "100":
            # The Viomi gateway reports business errors with non-standard HTTP
            # status codes (e.g. 900) plus a JSON body carrying code/desc.
            # Surface the real reason (e.g. "登录已过期，请重新登录") instead of
            # the bare HTTP status, which made the integration look stuck.
            desc = data.get("desc") or data.get("message") or repr(data)
            raise ViomiApiError(
                f"Viomi API returned code={code!r} (HTTP {status}): {desc}"
            )
        return data

    async def get_properties(
        self, props: list[tuple[int, int]]
    ) -> dict[tuple[int, int], Any]:
        """Fetch a batch of (siid, piid) properties in one request."""
        params = [{"did": self._did, "siid": siid, "piid": piid} for siid, piid in props]
        data = await self._call("get_properties", params)
        result = data.get("result", [])
        values: dict[tuple[int, int], Any] = {}
        for prop, item in zip(props, result):
            values[prop] = item.get("value")
        return values

    async def set_properties(self, values: dict[tuple[int, int], Any]) -> None:
        """Set one or more (siid, piid) properties in a single request."""
        params = [
            {"did": self._did, "siid": siid, "piid": piid, "value": value}
            for (siid, piid), value in values.items()
        ]
        await self._call("set_properties", params)


# ---------------------------------------------------------------------------
# Authentication helpers (account + SMS code -> token), no manual token needed.
# ---------------------------------------------------------------------------


def _app_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = dict(_APP_BASE_HEADERS)
    if extra:
        headers.update(extra)
    return headers


def _mob_base(data: dict[str, Any]) -> dict[str, Any]:
    """Unwrap the mobBaseRes envelope and validate the business code."""
    inner = data.get("mobBaseRes") or {}
    code = inner.get("code")
    if str(code) != "100":
        raise ViomiAuthError(
            f"code={code!r}: {inner.get('desc') or inner.get('message') or repr(inner)}"
        )
    return inner


def _parse_login_result(result: Any) -> str:
    """Extract the account token from the withSmsCode result field.

    Plaintext mode (no VIOMI-RES-CRYPT header sent): the result is either the
    token string itself (same shape as login/refresh.json) or a JSON object
    that embeds the token. If the server still answers with the encrypted hex
    blob captured in the HAR, raise a dedicated error so the user gets a
    clear message instead of a garbage token.
    """
    if isinstance(result, dict):
        for key in ("token", "accessToken", "authToken", "authorization"):
            value = result.get(key)
            if isinstance(value, str) and value:
                return value
        raise ViomiAuthError(f"登录响应中未找到 token 字段: {list(result.keys())}")
    if isinstance(result, str):
        if len(result) >= 64 and _HEX_RE.match(result):
            raise ViomiEncryptedResponseError(
                "登录成功但响应仍为加密数据（result 为 hex 密文）。"
                "请在真机环境重试或反馈此错误以补充解密支持。"
            )
        if result:
            return result
    raise ViomiAuthError(f"无法解析登录响应 result: {result!r}")


async def async_login_with_password(
    session: aiohttp.ClientSession, account: str, password: str
) -> dict[str, Any]:
    """Log in with mobile number + password.

    Verified against the live backend (2026-10-30): the server accepts
    ``account=<plaintext mobile>&pwd=<md5(password) hex>`` and answers with a
    plaintext JSON envelope (as long as we do not send VIOMI-RES-CRYPT).

    Returns ``{"token", "user_id", "expire_time"}``.
    """
    pwd_hash = hashlib.md5(password.encode()).hexdigest()
    params = urllib.parse.urlencode(
        {"account": account, "pwd": pwd_hash, "sourceChannel": SMS_SOURCE_CHANNEL}
    )
    url = f"{PASSWORD_LOGIN_URL}?{params}"
    headers = _app_headers({"v-d-user-id": "", "v-d-region": ""})
    try:
        async with session.get(
            url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)
        ) as resp:
            data = await resp.json(content_type=None)
    except aiohttp.ClientError as err:
        raise ViomiApiError(f"HTTP error during password login: {err}") from err
    if data is None:
        raise ViomiAuthError("登录失败：非 JSON 响应")
    inner = _mob_base(data)
    result = inner.get("result")
    if not isinstance(result, dict):
        # Encrypted blob or unexpected shape - the caller cannot recover.
        raise ViomiEncryptedResponseError(
            f"密码登录响应格式异常: {str(result)[:80]!r}"
        )
    token = result.get("token")
    if not token:
        raise ViomiAuthError(f"登录响应中未找到 token 字段: {list(result.keys())}")
    user_base = result.get("userBaseInfo") or {}
    return {
        "token": token,
        "user_id": str(user_base.get("id") or ""),
        "expire_time": result.get("expireTime"),
    }


async def async_send_sms_code(session: aiohttp.ClientSession, mobile: str) -> None:
    """Ask the Viomi backend to send a login SMS code to *mobile*."""
    headers = _app_headers(
        {
            "token": "",
            "Authorization_v1": "",
            "v-d-user-id": "",
            "X-Timestamp": str(int(time.time() * 1000)),
            "X-Nonce": uuid.uuid4().hex[:12],
            "X-APP-Id": "viomi_app",
        }
    )
    url = f"{SEND_SMS_CODE_URL}?mobile={mobile}"
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            data = await resp.json(content_type=None)
    except aiohttp.ClientError as err:
        raise ViomiApiError(f"HTTP error requesting SMS code: {err}") from err
    if data is None:
        raise ViomiAuthError("发送验证码失败：非 JSON 响应")
    _mob_base(data)


async def async_login_with_sms(
    session: aiohttp.ClientSession, mobile: str, code: str
) -> str:
    """Exchange the SMS code for an account token (plaintext mode)."""
    body = {
        "mobile": mobile,
        "authCode": code,
        "sourceChannel": SMS_SOURCE_CHANNEL,
        "appChannel": SMS_APP_CHANNEL,
    }
    headers = _app_headers({"Content-Type": "application/json; charset=utf-8"})
    try:
        async with session.post(
            SMS_LOGIN_URL,
            json=body,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            data = await resp.json(content_type=None)
    except aiohttp.ClientError as err:
        raise ViomiApiError(f"HTTP error during SMS login: {err}") from err
    if data is None:
        raise ViomiAuthError("登录失败：非 JSON 响应")
    inner = _mob_base(data)
    return _parse_login_result(inner.get("result"))


async def async_refresh_login(
    session: aiohttp.ClientSession, token: str
) -> dict[str, Any]:
    """Validate / keep alive a token.

    Returns ``{"token", "user_id", "expire_time"}``; raises ViomiAuthError
    when the server rejects the token (entry should go through re-auth).
    """
    url = f"{LOGIN_REFRESH_URL}?token={token}"
    try:
        async with session.get(
            url,
            headers=_app_headers(),
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            data = await resp.json(content_type=None)
    except aiohttp.ClientError as err:
        raise ViomiApiError(f"HTTP error refreshing login: {err}") from err
    if data is None:
        raise ViomiAuthError("token 校验失败：非 JSON 响应")
    inner = _mob_base(data)
    user_base = inner.get("userBaseInfo") or {}
    return {
        "token": inner.get("token") or token,
        "user_id": str(user_base.get("id") or ""),
        "expire_time": inner.get("expireTime"),
    }


async def async_fetch_devices(
    session: aiohttp.ClientSession, token: str
) -> list[dict[str, Any]]:
    """Fetch the account's device list; only the token is required.

    Returns every device as a dict; use :func:`filter_airconditioners` to
    narrow the list down to air conditioners.
    """
    url = f"{DEVICE_LIST_URL}?needSku=1&shareDevice=1"
    headers = _app_headers(
        {
            "authorization_v1": token,
            "token": token,
            "X-Viomi-Source": "app",
        }
    )
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            data = await resp.json(content_type=None)
    except aiohttp.ClientError as err:
        raise ViomiApiError(f"HTTP error fetching device list: {err}") from err
    if data is None:
        raise ViomiAuthError("获取设备列表失败：非 JSON 响应")
    # NOTE: unlike the ms.viomi.com.cn endpoints this one has no mobBaseRes
    # wrapper - the envelope is {code, desc, result} at top level.
    if str(data.get("code")) != "100":
        raise ViomiAuthError(
            f"code={data.get('code')!r}: {data.get('desc') or repr(data)[:200]}"
        )
    result = data.get("result") or {}
    devices: list[dict[str, Any]] = []
    for dev in result.get("ownDeviceList") or []:
        devices.append(
            {
                "did": str(dev.get("did", "")),
                "name": dev.get("name", ""),
                "model": dev.get("model", ""),
                "product_type": dev.get("productTypeName", ""),
                "online": bool(dev.get("onLineFlag")),
            }
        )
    return devices


def filter_airconditioners(  # kept for backwards compat; prefer resolve_profile()
    devices: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep only devices that look like air conditioners."""
    return [
        d
        for d in devices
        if d.get("product_type") == "air-conditioner"
        or "aircondition" in str(d.get("model", "")).lower()
    ]
