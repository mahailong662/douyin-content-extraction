"""秘密脱敏 (M07 兜底防线, M05 写 state.json 前).

覆盖 4 类抖音 Cookie 字段 + 通用敏感词. 详见 component spec M07 §security.
"""

from __future__ import annotations

import re
from typing import List, Tuple

# 预编译正则: 匹配 cookie=xxx, sessionid: xxx, sid_tt=xxx 等模式
# 注意: 顺序敏感, 长前缀必须在前
_SCRUB_PATTERNS: List[Tuple[re.Pattern, str]] = [
    # douyin-specific cookies
    (re.compile(r"(?i)(sessionid_ss)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(sessionid)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(sid_tt)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(sid_ucp_v1)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(sid_guard)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(ssid_ucp_sso_v1)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(uid_tt_ss)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(uid_tt)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(ttwid)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(toutiao_sso_user_ss)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(toutiao_sso_user)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(passport_csrf_token_default)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(passport_csrf_token)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(passport_auth_status_ss)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(passport_auth_status)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)(odin_tt)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    # generic
    (re.compile(r"(?i)\b(cookie)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    # authorization: 包括 "Authorization: Bearer xxx" / "Basic xxx" / 直接 token
    (re.compile(r"(?i)\bauthorization\s*[:=]\s*(?:bearer|basic|token)?\s*[^\s;,]+"), "Authorization=***"),
    (re.compile(r"(?i)\b(api[_-]?key)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)\b(token)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
    (re.compile(r"(?i)\b(secret)\s*[=:]\s*[^\s;,]+"), r"\1=***"),
]


def scrub(text: str) -> str:
    """对一段字符串脱敏所有已知 secret 模式.

    Example:
        >>> scrub("cookie=abc123; sessionid=xyz; ok=1")
        'cookie=***; sessionid=***; ok=1'
    """
    if not text:
        return text
    out = text
    for pattern, replacement in _SCRUB_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def contains_secret(text: str) -> bool:
    """检查字符串是否包含 secret (用于 VR-005 扫描)."""
    if not text:
        return False
    for pattern, _ in _SCRUB_PATTERNS:
        # 还原替换字符串, 反向检查是否匹配原 key=value 模式
        # 简单方法: 直接尝试 sub 看是否变化
        if pattern.sub("", text) != text:
            return True
    return False


__all__ = ["scrub", "contains_secret"]
