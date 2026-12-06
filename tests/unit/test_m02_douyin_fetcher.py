from __future__ import annotations

import asyncio

import pytest

from dce_001.exceptions import AuthError, DataError, ExternalError, InputError
from dce_001.m02_douyin_fetcher import F2DouyinFetcher


def _raw(media_id: str, *, bit_rate: bool = False) -> dict:
    video = {"play_addr": {"url_list": [f"https://cdn.test/{media_id}.mp4"]}}
    if bit_rate:
        video["bit_rate"] = [
            {"play_addr": {"url_list": [f"https://hd.test/{media_id}.mp4"]}}
        ]
    return {
        "aweme_id": media_id,
        "desc": f"标题 {media_id}",
        "create_time": 1_700_000_000,
        "statistics": {"digg_count": 12, "comment_count": 3},
        "video": video,
    }


def test_maps_required_fields_and_prefers_bitrate_url():
    async def page(*_):
        return {"aweme_list": [_raw("a1", bit_rate=True)], "has_more": 0}

    fetcher = F2DouyinFetcher(page_fetcher=page)
    items = fetcher.get_list("SEC_UID", "safe-cookie")

    assert len(items) == 1
    assert items[0].media_id == "a1"
    assert items[0].title == "标题 a1"
    assert items[0].like_count == 12
    assert items[0].comment_count == 3
    assert items[0].video_url == "https://hd.test/a1.mp4"
    assert fetcher.get_meta("a1") is items[0]
    assert fetcher.get_video_url("a1") == items[0].video_url


def test_paginates_and_deduplicates():
    calls = []

    async def page(_sec_uid, _cookie, cursor, _count):
        calls.append(cursor)
        if cursor == 0:
            return {
                "aweme_list": [_raw("a1"), _raw("a2")],
                "has_more": 1,
                "max_cursor": 10,
            }
        return {"aweme_list": [_raw("a2"), _raw("a3")], "has_more": 0}

    items = F2DouyinFetcher(page_fetcher=page).get_list("SEC_UID", "cookie")
    assert [item.media_id for item in items] == ["a1", "a2", "a3"]
    assert calls == [0, 10]


def test_max_items_stops_early():
    async def page(*_):
        return {"aweme_list": [_raw("a1"), _raw("a2")], "has_more": 1, "max_cursor": 9}

    items = F2DouyinFetcher(max_items=1, page_fetcher=page).get_list(
        "SEC_UID", "cookie"
    )
    assert [item.media_id for item in items] == ["a1"]


@pytest.mark.parametrize(
    ("sec_uid", "cookie", "error"),
    [
        ("", "cookie", InputError),
        ("SEC_UID", "", AuthError),
    ],
)
def test_rejects_missing_required_input(sec_uid, cookie, error):
    async def page(*_):
        raise AssertionError("must not call upstream")

    with pytest.raises(error):
        F2DouyinFetcher(page_fetcher=page).get_list(sec_uid, cookie)


def test_maps_auth_error_without_leaking_cookie():
    secret = "VERY_SECRET_COOKIE"

    async def page(*_):
        raise RuntimeError(f"cookie unauthorized: {secret}")

    with pytest.raises(AuthError) as caught:
        F2DouyinFetcher(page_fetcher=page).get_list("SEC_UID", secret)
    assert secret not in str(caught.value)


def test_maps_network_error():
    async def page(*_):
        raise TimeoutError("slow")

    with pytest.raises(ExternalError) as caught:
        F2DouyinFetcher(page_fetcher=page).get_list("SEC_UID", "cookie")
    assert caught.value.reason == "douyin_network_failure"


def test_maps_f2_retry_exhaustion_to_auth_error():
    APIRetryExhaustedError = type("APIRetryExhaustedError", (Exception,), {})

    async def page(*_):
        raise APIRetryExhaustedError("empty response")

    with pytest.raises(AuthError):
        F2DouyinFetcher(page_fetcher=page).get_list("SEC_UID", "cookie")


@pytest.mark.parametrize(
    "page_data",
    [
        {"has_more": 0},
        {"aweme_list": [{"aweme_id": "broken"}], "has_more": 0},
        {"aweme_list": [], "has_more": 1},
    ],
)
def test_rejects_malformed_response(page_data):
    async def page(*_):
        return page_data

    with pytest.raises(DataError):
        F2DouyinFetcher(page_fetcher=page).get_list("SEC_UID", "cookie")


def test_can_be_called_when_event_loop_is_already_running():
    async def page(*_):
        return {"aweme_list": [_raw("a1")], "has_more": 0}

    async def caller():
        return F2DouyinFetcher(page_fetcher=page).get_list("SEC_UID", "cookie")

    assert asyncio.run(caller())[0].media_id == "a1"
