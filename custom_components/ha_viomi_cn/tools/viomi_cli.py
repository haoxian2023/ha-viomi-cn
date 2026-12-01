#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Viomi account CLI - reproduces the captured login flow end to end.

Zero third-party dependencies (stdlib urllib only), so it runs anywhere:

    python viomi_cli.py send 13800138000        # send SMS code
    python viomi_cli.py login 13800138000 123456 # exchange code for token
    python viomi_cli.py devices                 # list account devices
    python viomi_cli.py refresh                 # token keep-alive check
    python viomi_cli.py props 1000000000        # read AC properties via RPC

The token is persisted to .viomi_credentials.json next to this script, so
subsequent commands (and the Home Assistant entry) can reuse it.
"""
import gzip
import json
import sys
import time
import uuid
import zlib
from pathlib import Path

import urllib.request
import urllib.error
import ssl

SMS_LOGIN_BASE = "https://ms.viomi.com.cn/user-web/services/login"
DEVICE_LIST_URL = "https://app-home.viomi.com.cn/api/smarthome/web/multi/family/devices"
RPC_URL = "https://app-home.viomi.com.cn/api/device/open-api/v1/inner/rpc"
CREDS_PATH = Path(__file__).resolve().parent.parent / ".viomi_credentials.json"

BASE_HEADERS = {
    "User-Agent": "okhttp/4.9.0",
    "Accept-Encoding": "gzip",
    "Connection": "Keep-Alive",
    "appv": "5.29.2",
    "ver": "5.29.2",
    "language": "zh_CN",
    "timezone": "Asia/Shanghai",
    "region": "CN",
    "model": "Android",
    "package_name": "com.yunmi.water",
}

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def http_json(method: str, url: str, headers=None, body=None):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json; charset=utf-8")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=20) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    else:
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass
    return json.loads(raw.decode("utf-8", "replace"))


def unwrap(data):
    inner = data.get("mobBaseRes") or {}
    code = str(inner.get("code"))
    if code == "1002":
        raise SystemExit(
            "[FAIL] 1002 版本风控: sendLoginSmsCode 强制要求有效 X-Signature (RSA-2048), "
            "需反编译 App 还原签名算法。替代路径: 在云米 App 登录页点'获取验证码', "
            "然后把验证码交给 login 命令 (withSmsCode 不需要签名)"
        )
    if code == "1001":
        raise SystemExit(
            "[FAIL] 1001 验签失败: X-Signature 已被受理但内容不正确 (签名输入/密钥不对)"
        )
    if str(inner.get("code")) != "100":
        raise SystemExit(f"[FAIL] code={inner.get('code')!r} desc={inner.get('desc')!r}")
    return inner


def load_creds():
    if CREDS_PATH.exists():
        return json.loads(CREDS_PATH.read_text(encoding="utf-8"))
    return {}


def save_creds(creds):
    CREDS_PATH.write_text(json.dumps(creds, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] credentials saved -> {CREDS_PATH}")


def cmd_send(mobile):
    headers = dict(BASE_HEADERS)
    headers.update({
        "token": "", "Authorization_v1": "", "v-d-user-id": "",
        "X-Timestamp": str(int(time.time() * 1000)),
        "X-Nonce": uuid.uuid4().hex[:12],
        "X-APP-Id": "viomi_app",
    })
    data = http_json("GET", f"{SMS_LOGIN_BASE}/sendLoginSmsCode?mobile={mobile}", headers)
    unwrap(data)
    print("[OK] SMS code sent")


def cmd_login(mobile, code):
    body = {"mobile": mobile, "authCode": code, "sourceChannel": 3, "appChannel": "yingyongbao"}
    data = http_json("POST", f"{SMS_LOGIN_BASE}/withSmsCode.json", dict(BASE_HEADERS), body)
    inner = unwrap(data)
    result = inner.get("result")
    if isinstance(result, dict):
        token = result.get("token") or ""
    elif isinstance(result, str) and len(result) >= 64 and all(c in "0123456789abcdefABCDEF" for c in result):
        raise SystemExit(
            "[FAIL] encrypted result blob returned even without VIOMI-RES-CRYPT; "
            "paste it back to the agent for decrypt analysis. First 64: " + result[:64]
        )
    else:
        token = result or ""
    if not token:
        raise SystemExit(f"[FAIL] no token in login response: {inner!r}")
    print(f"[OK] token = {token}")
    # validate + grab user_id
    info = http_json("GET", f"{SMS_LOGIN_BASE}/loginRefresh.json?token={token}", dict(BASE_HEADERS))
    inner2 = unwrap(info)
    user_id = str((inner2.get("userBaseInfo") or {}).get("id") or "")
    print(f"[OK] user_id = {user_id}, expire = {inner2.get('expireTime')}")
    save_creds({"mobile": mobile, "token": token, "user_id": user_id,
                "expire_time": inner2.get("expireTime"), "ts": int(time.time() * 1000)})


def cmd_login_pwd(mobile, password):
    """Password login - verified live 2026-10-30:
    account=<plaintext mobile>&pwd=<md5(password) hex>, no VIOMI-RES-CRYPT header."""
    import hashlib
    pwd_hash = hashlib.md5(password.encode()).hexdigest()
    url = (f"{SMS_LOGIN_BASE}/withPwd.json?account={mobile}&pwd={pwd_hash}"
           f"&sourceChannel=3")
    headers = dict(BASE_HEADERS)
    headers.update({"v-d-user-id": "", "v-d-region": ""})
    data = http_json("GET", url, headers)
    inner = unwrap(data)
    result = inner.get("result") or {}
    if not isinstance(result, dict) or not result.get("token"):
        raise SystemExit(f"[FAIL] unexpected login result: {str(result)[:120]}")
    token = result["token"]
    user_id = str((result.get("userBaseInfo") or {}).get("id") or "")
    print(f"[OK] token = {token}")
    print(f"[OK] user_id = {user_id}, expire = {result.get('expireTime')}")
    save_creds({"mobile": mobile, "token": token, "user_id": user_id,
                "expire_time": result.get("expireTime"), "ts": int(time.time() * 1000)})


def _token_or_stored(args):
    if len(args) >= 1:
        return args[0]
    creds = load_creds()
    if not creds.get("token"):
        raise SystemExit("[FAIL] no stored token; run 'login' first or pass token")
    return creds["token"]


def cmd_devices(args):
    token = _token_or_stored(args)
    headers = dict(BASE_HEADERS)
    headers.update({"authorization_v1": token, "token": token, "X-Viomi-Source": "app"})
    data = http_json("GET", DEVICE_LIST_URL + "?needSku=1&shareDevice=1", headers)
    if str(data.get("code")) != "100":
        raise SystemExit(f"[FAIL] code={data.get('code')!r} desc={data.get('desc')!r}")
    devs = (data.get("result") or {}).get("ownDeviceList") or []
    ac = [d for d in devs if d.get("productTypeName") == "air-conditioner"
          or "aircondition" in str(d.get("model", "")).lower()]
    print(f"[OK] {len(devs)} device(s), {len(ac)} air conditioner(s):")
    for d in ac:
        print(f"  did={d['did']:<12} {d['name']:<12} {d['model']:<26} online={d.get('onLineFlag')}")


def cmd_refresh(args):
    token = _token_or_stored(args)
    data = http_json("GET", f"{SMS_LOGIN_BASE}/loginRefresh.json?token={token}", dict(BASE_HEADERS))
    inner = unwrap(data)
    print(f"[OK] token valid, expire = {inner.get('expireTime')}")


def cmd_props(args):
    if not args:
        raise SystemExit("usage: props <did> [token]")
    did = args[0]
    token = _token_or_stored(args[1:])
    headers = {"User-Agent": "okhttp/4.9.0", "authorization_v1": token,
               "Content-Type": "application/json"}
    body = {"method": "get_properties", "id": "1",
            "params": [{"did": did, "siid": 2, "piid": 1}, {"did": did, "siid": 2, "piid": 4}]}
    data = http_json("POST", RPC_URL, headers, body)
    if str(data.get("code")) != "100":
        raise SystemExit(f"[FAIL] code={data.get('code')!r} desc={data.get('desc')!r}")
    print("[OK]", json.dumps(data.get("result"), ensure_ascii=False))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "send":
        cmd_send(args[0])
    elif cmd == "login":
        cmd_login(args[0], args[1])
    elif cmd == "login-pwd":
        cmd_login_pwd(args[0], args[1])
    elif cmd == "devices":
        cmd_devices(args)
    elif cmd == "refresh":
        cmd_refresh(args)
    elif cmd == "props":
        cmd_props(args)
    else:
        print(f"unknown command: {cmd}")
        print(__doc__)


if __name__ == "__main__":
    main()
