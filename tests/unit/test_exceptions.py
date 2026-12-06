"""测试 exceptions.py - 7 类异常 + 基类."""

import pytest
from dce_001.exceptions import (
    DCEError, InputError, AuthError, ExternalError,
    DataError, InternalError, ResourceError, Cancelled,
)


def test_dceerror_is_base():
    """所有 DCE-001 异常应继承 DCEError, 可被 except DCEError 捕获."""
    for cls in (InputError, AuthError, ExternalError, DataError, InternalError, ResourceError, Cancelled):
        assert issubclass(cls, DCEError)
        assert issubclass(cls, Exception)


def test_exception_carries_reason():
    e = InputError("empty_url")
    assert e.reason == "empty_url"
    assert "INPUT_ERROR" in str(e)
    assert "empty_url" in str(e)


def test_exception_with_detail():
    e = AuthError("cookie_invalid", detail="expired 2024-01-01")
    msg = str(e)
    assert "AUTH_ERROR" in msg
    assert "cookie_invalid" in msg
    assert "expired 2024-01-01" in msg


def test_can_catch_via_base():
    """except DCEError 应能捕获所有子类."""
    try:
        raise DataError("audio_corrupt")
    except DCEError as e:
        assert e.code == "DATA_ERROR"
        assert e.reason == "audio_corrupt"


def test_codes_are_distinct():
    codes = {cls.code for cls in (InputError, AuthError, ExternalError, DataError, InternalError, ResourceError, Cancelled)}
    assert len(codes) == 7
