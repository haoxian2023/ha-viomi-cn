# -*- coding: utf-8 -*-
"""Extract key Viomi login/device requests from a Reqable/HAR export.

用法:
    python extract_har.py <input.har> [output.txt]

脚本会从 HAR 中挑出与云米登录、设备列表、RPC 相关的请求，并把请求/响应
中的敏感字段（手机号、验证码、密码、token、user-id、MAC、内网 IP 等）
替换为 ***，方便安全地分享给他人或在 issue 中粘贴。

注意: 即便如此，输出仍可能包含设备名称、房间名等信息，公开前请自行复核。
"""
from __future__ import annotations

import json
import re
import sys

TARGETS = [
    "user-web/services/login/",
    "family/device/list/aggregation",
    "api/device/open-api/v1/inner/rpc",
    "getMiInfoByToken",
    "family/devices",
]

# 请求头 / JSON 字段名 -> 命中后整段打码
MASK_KEYS = {
    "phone", "mobile", "cell", "smscode", "code", "passwd", "password",
    "token", "authorization", "authorization_v1", "v-d-user-id", "userid",
    "user_id", "encrypttoken", "servicetoken", "cookies", "cookie",
    "signature", "x-signature", "mac", "localip",
}

_MAC_RE = re.compile(r"\b([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
_IP_RE = re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")
_MOBILE_RE = re.compile(r"\b1[3-9]\d{9}\b")
_LONG_HEX_RE = re.compile(r"\b[0-9a-fA-F]{24,}\b")


def scrub(text: str) -> str:
    """Mask phone numbers, tokens, MAC and private IPs in free text."""
    if not text:
        return text
    text = _MOBILE_RE.sub("1**********", text)
    text = _MAC_RE.sub("**:**:**:**:**:**", text)
    text = _IP_RE.sub("***.***.***.***", text)
    text = _LONG_HEX_RE.sub("***", text)
    return text


def scrub_json_obj(obj):
    """Recursively mask values whose key is sensitive."""
    if isinstance(obj, dict):
        return {
            k: ("***" if str(k).lower() in MASK_KEYS else scrub_json_obj(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [scrub_json_obj(v) for v in obj]
    if isinstance(obj, str):
        return scrub(obj)
    return obj


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2

    har_path = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else "login_flow.sanitized.txt"

    with open(har_path, "r", encoding="utf-8") as f:
        har = json.load(f)

    entries = har.get("log", {}).get("entries", [])
    lines: list[str] = []
    matched = 0

    for e in entries:
        req = e.get("request", {})
        url = req.get("url", "")
        if not any(t in url for t in TARGETS):
            continue
        matched += 1
        resp = e.get("response", {})
        started = e.get("startedDateTime", "?")

        lines.append("=" * 100)
        lines.append(f"[{started}] {req.get('method')} {scrub(url)}")
        lines.append(f"HTTP {resp.get('status')} {resp.get('statusText', '')}")

        hdrs = {h.get("name"): h.get("value") for h in req.get("headers", [])}
        lines.append("--- request headers ---")
        for k, v in hdrs.items():
            shown = "***" if str(k).lower() in MASK_KEYS else scrub(str(v))
            lines.append(f"  {k}: {shown}")

        body = req.get("postData", {}).get("text", "")
        if body:
            lines.append("--- request body ---")
            try:
                lines.append("  " + json.dumps(scrub_json_obj(json.loads(body)),
                                                ensure_ascii=False)[:4000])
            except (ValueError, TypeError):
                lines.append("  " + scrub(body[:4000]))

        rhdrs = {h.get("name"): h.get("value") for h in resp.get("headers", [])}
        lines.append("--- response headers ---")
        for k, v in rhdrs.items():
            shown = "***" if str(k).lower() in MASK_KEYS else scrub(str(v))
            lines.append(f"  {k}: {shown}")

        content = resp.get("content", {})
        text = content.get("text", "") or ""
        lines.append(
            f"--- response body (size={content.get('size')}, "
            f"mime={content.get('mimeType')}) ---"
        )
        try:
            lines.append("  " + json.dumps(scrub_json_obj(json.loads(text)),
                                            ensure_ascii=False)[:8000])
        except (ValueError, TypeError):
            lines.append("  " + scrub(text[:8000]))
        lines.append("")

    print(f"total entries: {len(entries)}, matched: {matched}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("written:", out_path)
    print("已脱敏，但设备名/房间名仍可能暴露信息，公开前请复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
