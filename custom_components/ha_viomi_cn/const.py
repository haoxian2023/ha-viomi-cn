"""Constants for the Viomi (云米) integration.

Device-specific property maps and value tables live with their profile under
``devices/`` — this module only holds what every device shares: endpoints,
config keys and the polling cadence.
"""
from __future__ import annotations

DOMAIN = "ha_viomi_cn"

CONF_DID = "did"
CONF_TOKEN = "auth_token"
CONF_API_URL = "api_url"
CONF_MOBILE = "mobile"
CONF_PASSWORD = "password"
CONF_USER_ID = "user_id"
CONF_SMS_CODE = "sms_code"
CONF_LOGIN_METHOD = "login_method"
# Multi-device support: mapping of did -> {name, model, product_type, online}.
# Lives in entry.options after the config flow / options flow (account-level).
CONF_DEVICES = "devices"
# User-defined entities: mapping of did -> [{platform, name, prop, ...}].
CONF_CUSTOM_ENTITIES = "custom_entities"

# --- endpoints (captured from the Viomi Home app via Reqable, 2026-10-30) ---
SMS_LOGIN_BASE = "https://ms.viomi.com.cn/user-web/services/login"
SEND_SMS_CODE_URL = f"{SMS_LOGIN_BASE}/sendLoginSmsCode"
SMS_LOGIN_URL = f"{SMS_LOGIN_BASE}/withSmsCode.json"
PASSWORD_LOGIN_URL = f"{SMS_LOGIN_BASE}/withPwd.json"
LOGIN_REFRESH_URL = f"{SMS_LOGIN_BASE}/loginRefresh.json"
DEVICE_LIST_URL = (
    "https://app-home.viomi.com.cn/api/smarthome/web/multi/family/devices"
)
DEFAULT_API_URL = "https://app-home.viomi.com.cn/api/device/open-api/v1/inner/rpc"

# Login body copied verbatim from the app capture.
SMS_SOURCE_CHANNEL = 3
SMS_APP_CHANNEL = "yingyongbao"

# Tokens survive ~90 days (expireTime in loginRefresh). Refresh the session
# every 6 hours so the entry outlives server-side session expiry.
TOKEN_KEEPALIVE_INTERVAL = 6 * 3600  # seconds
DEFAULT_SCAN_INTERVAL = 30  # seconds - matches the original inject node's 15s*2 poll cadence

MANUFACTURER = "VIOMI"
