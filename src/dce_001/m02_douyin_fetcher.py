"""M02 - 抖音内容获取适配器。

把 F2 的异步、平台相关返回值隔离为 DCE-001 内部的同步 ``MediaItem``
列表。Cookie 仅作为调用参数传入内存，不写入日志、状态或异常详情。
"""

from __future__ import annotations

import asyncio
import inspect
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional

from .entities import MediaItem
from .exceptions import AuthError, DataError, ExternalError, InputError

PageFetcher = Callable[[str, str, int, int], Awaitable[Dict[str, Any]]]


class F2DouyinFetcher:
    """基于 ``f2==0.0.1.7`` Python API 的 M02 生产适配器."""

    def __init__(
        self,
        *,
        page_size: int = 20,
        max_items: Optional[int] = None,
        request_timeout: int = 30,
        max_retries: int = 0,
        page_fetcher: Optional[PageFetcher] = None,
    ) -> None:
        if page_size <= 0:
            raise ValueError("page_size must be positive")
        if max_items is not None and max_items <= 0:
            raise ValueError("max_items must be positive or None")
        if request_timeout <= 0:
            raise ValueError("request_timeout must be positive")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self.page_size = page_size
        self.max_items = max_items
        self.request_timeout = request_timeout
        self.max_retries = max_retries
        self._page_fetcher = page_fetcher or self._fetch_f2_page
        self._cache: Dict[str, MediaItem] = {}

    def get_list(self, sec_uid: str, cookie: str) -> List[MediaItem]:
        """分页获取博主视频列表并映射为内部实体."""
        if not sec_uid or not sec_uid.strip():
            raise InputError("sec_uid_empty")
        if not cookie or not cookie.strip():
            raise AuthError("cookie_missing")

        try:
            items = _run_sync(self._fetch_all(sec_uid.strip(), cookie))
        except (InputError, AuthError, ExternalError, DataError):
            raise
        except Exception as exc:
            self._raise_mapped(exc)

        self._cache = {item.media_id: item for item in items}
        return items

    def get_meta(self, media_id: str) -> MediaItem:
        """返回最近一次 ``get_list`` 已获取的元信息."""
        try:
            return self._cache[media_id]
        except KeyError as exc:
            raise DataError("media_not_in_cache", detail=f"media_id={media_id}") from exc

    def get_video_url(self, media_id: str) -> str:
        """返回最近一次 ``get_list`` 已获取的视频播放 URL."""
        return self.get_meta(media_id).video_url

    async def _fetch_all(self, sec_uid: str, cookie: str) -> List[MediaItem]:
        cursor = 0
        seen_cursors = set()
        seen_ids = set()
        result: List[MediaItem] = []

        while True:
            if cursor in seen_cursors:
                raise DataError("pagination_cursor_loop")
            seen_cursors.add(cursor)

            try:
                page = await self._page_fetcher(
                    sec_uid, cookie, cursor, self.page_size
                )
            except Exception as exc:
                self._raise_mapped(exc)

            page = _as_dict(page)
            raw_items = page.get("aweme_list")
            if not isinstance(raw_items, list):
                raise DataError("invalid_aweme_list")

            mapped_on_page = 0
            for raw in raw_items:
                try:
                    item = _to_media_item(raw)
                except (KeyError, TypeError, ValueError):
                    continue
                if item.media_id in seen_ids:
                    continue
                seen_ids.add(item.media_id)
                result.append(item)
                mapped_on_page += 1
                if self.max_items is not None and len(result) >= self.max_items:
                    return result

            if raw_items and mapped_on_page == 0 and not result:
                raise DataError("no_valid_media_item")

            if not bool(page.get("has_more")):
                break
            next_cursor = page.get("max_cursor")
            if next_cursor is None:
                raise DataError("missing_next_cursor")
            try:
                cursor = int(next_cursor)
            except (TypeError, ValueError) as exc:
                raise DataError("invalid_next_cursor") from exc

        return result

    async def _fetch_f2_page(
        self, sec_uid: str, cookie: str, cursor: int, count: int
    ) -> Dict[str, Any]:
        # 延迟导入，让纯单元测试不依赖 F2 的启动副作用。
        from f2.apps.douyin.crawler import DouyinCrawler
        from f2.apps.douyin.model import UserPost
        from f2.apps.douyin.utils import ClientConfManager

        kwargs = {
            "cookie": cookie,
            "headers": _argus_headers(cookie, ClientConfManager.headers()),
            "proxies": ClientConfManager.proxies(),
            # F2 的数值表示总尝试次数；DCE 配置表示首次失败后的重试次数。
            "max_retries": self.max_retries + 1,
            "timeout": self.request_timeout,
        }
        params = UserPost(
            max_cursor=cursor,
            count=count,
            sec_user_id=sec_uid,
        )
        async with DouyinCrawler(kwargs) as crawler:
            response = await crawler.fetch_user_post(params)
        return _as_dict(response)

    @staticmethod
    def _raise_mapped(exc: Exception) -> None:
        """将上游异常归一化，且不把可能含 Cookie 的原消息带出."""
        name = exc.__class__.__name__.lower()
        message = str(exc).lower()
        if name in ("apiunauthorizederror", "apiretryexhaustederror"):
            raise AuthError(
                "cookie_invalid_or_unauthorized",
                detail=exc.__class__.__name__,
            ) from exc
        auth_markers = (
            "auth",
            "login",
            "unauthor",
            "forbidden",
            "cookie",
            "passport",
            "403",
        )
        if any(marker in name or marker in message for marker in auth_markers):
            raise AuthError(
                "cookie_invalid_or_unauthorized",
                detail=exc.__class__.__name__,
            ) from exc
        if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
            raise ExternalError(
                "douyin_network_failure",
                detail=exc.__class__.__name__,
            ) from exc
        raise ExternalError(
            "douyin_upstream_failure",
            detail=exc.__class__.__name__,
        ) from exc


def _cookie_value(cookie: str, name: str) -> str:
    """从 Cookie 头字符串中取出指定字段（不用于日志输出）。"""
    for part in cookie.split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        if key.strip() == name:
            return value.strip()
    return ""


def _argus_headers(cookie: str, base: Dict[str, Any]) -> Dict[str, Any]:
    """补齐抖音边缘网关 ArgusSecurityPlugin 要求的请求头.

    作品列表接口（``/aweme/v1/web/aweme/post/``）在边缘网关做业务前置校验，
    只带 Cookie 会被直接拒绝：

    - 缺少 ``x-tt-argus`` 时返回 ``403 Blocked by ArgusSecurityPlugin Uifid Not Found``
    - 缺少 ``uifid`` 时返回 ``403 ... Signature Not Found``

    这两个头必须成套出现，取值来自 Cookie 中的 ``UIFID``（缺失时退到
    ``UIFID_TEMP``）。头里携带的是设备指纹而非登录凭证，但仍不写入日志。
    """
    headers = dict(base)
    headers["x-tt-argus"] = "1"
    uifid = _cookie_value(cookie, "UIFID") or _cookie_value(cookie, "UIFID_TEMP")
    if uifid:
        headers["uifid"] = uifid
    return headers


def _run_sync(awaitable: Awaitable[List[MediaItem]]) -> List[MediaItem]:
    """在普通同步上下文和已有事件循环的上下文中安全执行协程."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(awaitable)

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, awaitable).result()


def _as_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        dumped = value.model_dump()
        if isinstance(dumped, dict):
            return dumped
    if inspect.isawaitable(value):
        raise DataError("unexpected_awaitable_response")
    raise DataError("invalid_page_response")


def _first_url(raw: Dict[str, Any]) -> str:
    video = raw["video"]
    candidates = []
    bit_rates = video.get("bit_rate") or []
    if bit_rates:
        candidates.append((bit_rates[0].get("play_addr") or {}).get("url_list"))
    candidates.append((video.get("play_addr") or {}).get("url_list"))

    for urls in candidates:
        if isinstance(urls, list):
            for url in urls:
                if isinstance(url, str) and url.startswith(("http://", "https://")):
                    return url
    raise ValueError("video URL missing")


def _to_media_item(raw: Any) -> MediaItem:
    if not isinstance(raw, dict):
        raise TypeError("media item must be a mapping")
    statistics = raw.get("statistics") or {}
    media_id = str(raw["aweme_id"]).strip()
    if not media_id:
        raise ValueError("empty aweme_id")
    timestamp = int(raw["create_time"])
    return MediaItem(
        media_id=media_id,
        title=str(raw.get("desc") or f"video_{media_id}"),
        publish_date=datetime.fromtimestamp(timestamp),
        like_count=int(statistics.get("digg_count") or 0),
        comment_count=int(statistics.get("comment_count") or 0),
        video_url=_first_url(raw),
    )


__all__ = ["F2DouyinFetcher", "PageFetcher"]
