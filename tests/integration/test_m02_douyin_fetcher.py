"""M02 真实网络集成测试。

只有显式提供环境变量时才运行，避免测试或证据文件持久化 Cookie。
"""

from __future__ import annotations

import os

import pytest

from dce_001.m02_douyin_fetcher import F2DouyinFetcher


@pytest.mark.integration
def test_real_creator_returns_media_items():
    sec_uid = os.getenv("DCE_M02_TEST_SEC_UID", "").strip()
    cookie = os.getenv("DOUYIN_COOKIE", "").strip()
    if not sec_uid or not cookie:
        pytest.skip("requires DCE_M02_TEST_SEC_UID and DOUYIN_COOKIE")

    items = F2DouyinFetcher(max_items=3).get_list(sec_uid, cookie)

    assert items
    assert all(item.media_id for item in items)
    assert all(item.title for item in items)
    assert all(item.video_url.startswith(("http://", "https://")) for item in items)
    assert all(item.publish_date.year >= 2016 for item in items)
