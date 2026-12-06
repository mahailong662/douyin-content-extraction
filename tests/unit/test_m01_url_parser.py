"""测试 M01 URL 解析 - 5 个 case."""

import re
import pytest
from unittest import mock
from urllib.parse import quote

from dce_001.m01_url_parser import parse, _resolve_short_link
from dce_001.exceptions import InputError, ExternalError


VALID_SEC_UID = "MS4wLjABAAAA" + "x" * 40  # MS4w 开头 + 44 字符


# ============================================================
# Case 1: 纯 sec_uid 直返
# ============================================================

def test_pure_sec_uid_returned_as_is():
    result = parse(VALID_SEC_UID)
    assert result == VALID_SEC_UID


def test_pure_sec_uid_with_whitespace_stripped():
    result = parse(f"  {VALID_SEC_UID}  ")
    assert result == VALID_SEC_UID


# ============================================================
# Case 2: 标准 URL
# ============================================================

def test_standard_douyin_user_url():
    url = f"https://www.douyin.com/user/{VALID_SEC_UID}"
    result = parse(url)
    assert result == VALID_SEC_UID


def test_standard_url_with_https():
    url = f"https://douyin.com/user/{VALID_SEC_UID}"
    result = parse(url)
    assert result == VALID_SEC_UID


# ============================================================
# Case 3: 短链 (mock)
# ============================================================

def test_short_link_resolved_via_head():
    """短链应该通过 requests.head 跟随 302 提取 sec_uid."""
    final_url = f"https://www.douyin.com/user/{VALID_SEC_UID}"
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.url = final_url

    with mock.patch("dce_001.m01_url_parser.requests.head", return_value=mock_response):
        result = parse("https://v.douyin.com/abc123/")
    assert result == VALID_SEC_UID


def test_short_link_non_302_status_raises_external():
    mock_response = mock.Mock()
    mock_response.status_code = 404
    mock_response.url = "https://v.douyin.com/abc123"

    with mock.patch("dce_001.m01_url_parser.requests.head", return_value=mock_response):
        with pytest.raises(ExternalError, match="short_link_http"):
            parse("https://v.douyin.com/abc123")


def test_short_link_no_sec_uid_in_final_raises():
    """302 后 URL 不含 sec_uid 时报错."""
    mock_response = mock.Mock()
    mock_response.status_code = 200
    mock_response.url = "https://www.douyin.com/discover"  # 无 sec_uid

    with mock.patch("dce_001.m01_url_parser.requests.head", return_value=mock_response):
        with pytest.raises(ExternalError, match="short_link_no_sec_uid"):
            parse("https://v.douyin.com/abc123")


def test_short_link_network_error_raises_external():
    import requests
    with mock.patch(
        "dce_001.m01_url_parser.requests.head",
        side_effect=requests.ConnectionError("dns fail"),
    ):
        with pytest.raises(ExternalError, match="short_link_network"):
            parse("https://v.douyin.com/abc123")


# ============================================================
# Case 4: 空字符串
# ============================================================

def test_empty_string_raises_input_error():
    with pytest.raises(InputError, match="empty_url"):
        parse("")


def test_whitespace_only_raises_input_error():
    with pytest.raises(InputError, match="empty_url"):
        parse("   ")


# ============================================================
# Case 5: 非法 URL
# ============================================================

def test_non_douyin_url_raises():
    with pytest.raises(InputError, match="format_invalid"):
        parse("https://example.com/user/abc")


def test_random_text_raises():
    with pytest.raises(InputError, match="format_invalid"):
        parse("not a url at all")
