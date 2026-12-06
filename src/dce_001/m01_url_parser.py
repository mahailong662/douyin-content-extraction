"""M01 - URL 解析与校验.

输入: 用户给的抖音博主主页 URL (短链或 sec_uid 形式)
输出: 标准化 sec_uid 字符串
错误: InputError (格式/空) / ExternalError (短链 302 跟随失败或超时)

详见 component spec M01 + product spec FR-001.
"""

from __future__ import annotations

import re
from typing import Final

import requests

from .exceptions import ExternalError, InputError


# 预编译正则
_RE_SEC_UID: Final[re.Pattern] = re.compile(r"^MS4w[A-Za-z0-9_-]+$")
_RE_USER_URL: Final[re.Pattern] = re.compile(
    r"^https?://(?:www\.)?douyin\.com/user/([A-Za-z0-9_-]+)"
)
_RE_SHORT_URL: Final[re.Pattern] = re.compile(
    r"^https?://v\.douyin\.com/[A-Za-z0-9_-]+/?$"
)
_RE_SEC_UID_IN_PATH: Final[re.Pattern] = re.compile(r"MS4w[A-Za-z0-9_-]+")

_SHORT_TIMEOUT: Final[int] = 10


def parse(url: str) -> str:
    """把 URL 解析为 sec_uid.

    支持形式:
    - 纯 sec_uid: "MS4wLjABAAAA..."
    - 标准 URL: "https://www.douyin.com/user/MS4wLjABAAAA..."
    - 短链: "https://v.douyin.com/abc123" (HEAD 跟随 302)

    失败抛 InputError 或 ExternalError.
    """
    url = (url or "").strip()
    if not url:
        raise InputError("empty_url")

    # 1. 已是 sec_uid
    if _RE_SEC_UID.match(url):
        return url

    # 2. 标准 URL
    m = _RE_USER_URL.match(url)
    if m:
        return m.group(1)

    # 3. 短链 (HEAD 跟随)
    if _RE_SHORT_URL.match(url) or "v.douyin.com" in url:
        return _resolve_short_link(url)

    raise InputError("format_invalid", detail=url[:80])


def _resolve_short_link(url: str) -> str:
    """通过 HEAD 请求跟随短链 302 跳转, 提取 sec_uid."""
    try:
        r = requests.head(
            url,
            allow_redirects=True,
            timeout=_SHORT_TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0"},
        )
    except requests.RequestException as e:
        raise ExternalError(
            "short_link_network",
            detail=f"{type(e).__name__}: {str(e)[:80]}",
        )

    if r.status_code >= 400:
        raise ExternalError("short_link_http", detail=f"status={r.status_code}")

    # 从最终 URL 提取 sec_uid
    final = r.url
    m = _RE_SEC_UID_IN_PATH.search(final)
    if not m:
        raise ExternalError(
            "short_link_no_sec_uid",
            detail=f"final_url={final[:80]}",
        )
    return m.group(0)


__all__ = ["parse"]
