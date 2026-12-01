"""Constants for the Viomi Air Conditioner (云米空调) integration.

The property map below reproduces, one-to-one, the (siid, piid) pairs that
the original Node-RED flow polled every 30 seconds via `get_properties` and
wrote via `set_properties`. Mapping is done by (siid, piid) key rather than
by raw array index, which also fixes a couple of index-drift bugs present
in the original flow (e.g. the "新风功能" / fresh-air select node read
`result[2]` — the target-temperature slot — instead of `result[16]`).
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
# Multi-device support: mapping of did -> {name, model}. Lives in
# entry.options after the config flow / options flow (account-level entry).
CONF_DEVICES = "devices"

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
DEFAULT_MODEL = "Milano2Max"
DEFAULT_NAME = "云米空调"

# --- siid/piid property map ------------------------------------------------
PROP_POWER = (2, 1)           # bool        开关
PROP_MODE = (2, 2)            # int 1-5     运行模式
PROP_ROOM_TEMP = (2, 3)       # float       室内温度（只读）
PROP_TARGET_TEMP = (2, 4)     # float 16-31 目标温度
PROP_ECO = (2, 7)             # bool        节能模式（仅制冷模式下生效）
PROP_SLEEP = (2, 13)          # bool        睡眠模式
PROP_FAN_SPEED = (3, 2)       # int 0-5     风速
PROP_LR_SWING_ON = (3, 3)     # bool        左右扫风开关（由左右扫风功能派生）
PROP_UD_SWING_ON = (3, 4)     # bool        上下扫风开关（由上下扫风功能派生）
PROP_LR_SWING_MODE = (3, 5)   # int 0-9     左右扫风功能
PROP_UD_SWING_MODE = (3, 6)   # int 0-8     上下扫风(swing_mode)
PROP_LIGHT = (6, 1)           # bool        灯光
PROP_VOICE = (8, 4)           # bool        语音开关
PROP_AI_MODE = (8, 5)         # bool        AI智能
PROP_SELF_CLEAN = (8, 9)      # bool        自清洁
PROP_UNKNOWN_ATTR = (8, 10)   # ?           未知属性（原流程中同样未解析用途）
PROP_FRESH_AIR = (8, 14)      # int 0-4     新风功能

ALL_PROPS: list[tuple[int, int]] = [
    PROP_POWER,
    PROP_MODE,
    PROP_TARGET_TEMP,
    PROP_ROOM_TEMP,
    PROP_FAN_SPEED,
    PROP_LIGHT,
    PROP_SLEEP,
    PROP_VOICE,
    PROP_ECO,
    PROP_AI_MODE,
    PROP_LR_SWING_ON,
    PROP_LR_SWING_MODE,
    PROP_UD_SWING_ON,
    PROP_UD_SWING_MODE,
    PROP_SELF_CLEAN,
    PROP_UNKNOWN_ATTR,
    PROP_FRESH_AIR,
]

# --- value <-> label maps (labels kept in Chinese to match the original UI) -
HVAC_MODE_MAP = {1: "auto", 2: "cool", 3: "heat", 4: "dry", 5: "fan_only"}
HVAC_MODE_MAP_REV = {v: k for k, v in HVAC_MODE_MAP.items()}

FAN_MODE_MAP = {0: "自动", 1: "静音", 2: "低速", 3: "中速", 4: "高速", 5: "超强"}
FAN_MODE_MAP_REV = {v: k for k, v in FAN_MODE_MAP.items()}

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
UD_SWING_MAP_REV = {v: k for k, v in UD_SWING_MAP.items()}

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
LR_SWING_MAP_REV = {v: k for k, v in LR_SWING_MAP.items()}

FRESH_AIR_MAP = {0: "关闭", 1: "自动", 2: "低速", 3: "中速", 4: "高速"}
FRESH_AIR_MAP_REV = {v: k for k, v in FRESH_AIR_MAP.items()}

MIN_TEMP = 16
MAX_TEMP = 31
TEMP_STEP = 0.5
