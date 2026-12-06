"""测试 secret_filter.py - secret 脱敏 (defense in depth)."""

import pytest
from dce_001.secret_filter import scrub, contains_secret


# ============================================================
# scrub() 测试
# ============================================================

def test_scrub_empty():
    assert scrub("") == ""
    assert scrub(None) is None


def test_scrub_sessionid():
    s = "sessionid=abc123def456"
    out = scrub(s)
    assert "sessionid=***" in out
    assert "abc123def456" not in out


def test_scrub_sessionid_ss():
    """sessionid_ss 必须先匹配 (长前缀在前)."""
    s = "sessionid_ss=xxxx; sessionid=yyyy"
    out = scrub(s)
    assert "sessionid_ss=***" in out
    assert "sessionid=***" in out
    assert "xxxx" not in out
    assert "yyyy" not in out


def test_scrub_sid_tt():
    s = "sid_tt=my-sid-value; odin_tt=another"
    out = scrub(s)
    assert "sid_tt=***" in out
    assert "odin_tt=***" in out
    assert "my-sid-value" not in out
    assert "another" not in out


def test_scrub_passport():
    s = "passport_csrf_token=csrf123; passport_auth_status=ss1"
    out = scrub(s)
    assert "passport_csrf_token=***" in out
    assert "passport_auth_status=***" in out


def test_scrub_ttwid():
    s = "ttwid=abc%7Cdef%7C123"
    out = scrub(s)
    assert "ttwid=***" in out
    assert "abc" not in out


def test_scrub_generic_cookie():
    s = "Cookie: cookie1=value1"
    out = scrub(s)
    # 通用 cookie 模式 (单词 "cookie") 触发
    assert "***" in out or "cookie=***" in out


def test_scrub_authorization():
    s = "Authorization: Bearer eyJhbGc..."
    out = scrub(s)
    assert "***" in out
    assert "eyJhbGc" not in out


def test_scrub_token():
    s = "api_key=sk-12345; other=ok"
    out = scrub(s)
    assert "api_key=***" in out
    assert "sk-12345" not in out
    assert "other=ok" in out  # 非 secret 不动


def test_scrub_preserves_non_secrets():
    s = "正常中文 + url=https://example.com; a=1"
    out = scrub(s)
    assert "正常中文" in out
    assert "url=https://example.com" in out
    assert "a=1" in out


def test_scrub_realistic_douyin_cookie():
    """模拟真实抖音 Cookie 字符串."""
    s = (
        "ttwid=1%7Cabcd%7C123; "
        "odin_tt=0123456789abcdef; "
        "passport_csrf_token=abcd1234; "
        "passport_csrf_token_default=efgh5678; "
        "sid_tt=mysidvalue; "
        "uid_tt=59b0f0eb; "
        "uid_tt_ss=59b0f0ebss; "
        "sessionid=mysession; "
        "sessionid_ss=mysessionss; "
        "sid_ucp_v1=1.0.0-x; "
        "sid_guard=guardvalue; "
        "ssid_ucp_sso_v1=1.0.0-y; "
        "toutiao_sso_user=b70d; "
        "toutiao_sso_user_ss=b70dss; "
        "passport_auth_status=efgh; "
        "passport_auth_status_ss=efghss"
    )
    out = scrub(s)
    # 任何具体值都不应出现在输出中
    for sensitive in ("0123456789abcdef", "abcd1234", "efgh5678", "mysidvalue", "59b0f0eb", "mysession", "guardvalue", "b70d", "efgh"):
        assert sensitive not in out, f"secret '{sensitive}' leaked in scrub output"
    # 关键字标记应在
    assert "ttwid=***" in out
    assert "sessionid=***" in out
    assert "passport_csrf_token=***" in out


# ============================================================
# contains_secret() 测试
# ============================================================

def test_contains_secret_negative():
    assert contains_secret("") is False
    assert contains_secret(None) is False
    assert contains_secret("正常中文 + url=https://example.com") is False


def test_contains_secret_positive():
    assert contains_secret("sessionid=abc") is True
    assert contains_secret("Cookie: cookie1=val1") is True
    assert contains_secret("api_key=sk-xyz") is True
