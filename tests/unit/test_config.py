"""测试 config.py - 配置加载 + 优先级 + 校验."""

import os
import pytest
import tempfile
from pathlib import Path
from unittest import mock

from dce_001.config import load_config, AppConfig
from dce_001.exceptions import InputError


def test_default_config():
    """无 config.toml / 无 .env / 无 env var, 应返回默认值."""
    with mock.patch.dict(os.environ, {}, clear=True):
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                cfg = load_config()
            finally:
                os.chdir(old_cwd)
    assert cfg.douyin_cookie == ""  # 缺
    assert cfg.model.size == "small"
    assert cfg.fetch.timeout_seconds == 30


def test_env_var_overrides_default():
    """DOUYIN_COOKIE 环境变量应被加载."""
    with mock.patch.dict(os.environ, {"DOUYIN_COOKIE": "test-cookie"}, clear=True):
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                cfg = load_config()
            finally:
                os.chdir(old_cwd)
    assert cfg.douyin_cookie == "test-cookie"


def test_toml_overrides_default():
    """config.toml 应覆盖默认值."""
    with mock.patch.dict(os.environ, {}, clear=True):
        with tempfile.TemporaryDirectory() as tmp:
            toml_path = Path(tmp) / "config.toml"
            toml_path.write_text(
                '[model]\nsize = "medium"\n[fetch]\ntimeout_seconds = 60\n',
                encoding="utf-8",
            )
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                cfg = load_config(config_path=toml_path)
            finally:
                os.chdir(old_cwd)
    assert cfg.model.size == "medium"
    assert cfg.fetch.timeout_seconds == 60


def test_env_overrides_toml():
    """环境变量应覆盖 config.toml (优先级最高)."""
    with mock.patch.dict(os.environ, {"DOUYIN_COOKIE": "env-cookie"}, clear=True):
        with tempfile.TemporaryDirectory() as tmp:
            toml_path = Path(tmp) / "config.toml"
            toml_path.write_text(
                '[model]\nsize = "base"\n',
                encoding="utf-8",
            )
            old_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                cfg = load_config(config_path=toml_path)
            finally:
                os.chdir(old_cwd)
    assert cfg.douyin_cookie == "env-cookie"  # env wins
    assert cfg.model.size == "base"  # toml wins over default


def test_validate_missing_cookie_raises():
    cfg = AppConfig()
    cfg.douyin_cookie = ""  # 缺
    with pytest.raises(InputError, match="DOUYIN_COOKIE"):
        cfg.validate()


def test_validate_invalid_model_size():
    cfg = AppConfig(douyin_cookie="x")
    cfg.model.size = "ultra-large"  # 不在白名单
    with pytest.raises(InputError, match="model.size"):
        cfg.validate()


def test_validate_invalid_subdir_layout():
    cfg = AppConfig(douyin_cookie="x")
    cfg.output.subdir_layout = "random"  # 不在白名单
    with pytest.raises(InputError, match="subdir_layout"):
        cfg.validate()


def test_validate_passes_for_valid():
    cfg = AppConfig(douyin_cookie="x")
    cfg.validate()  # 不抛


def test_validate_accepts_turbo_fast_mode():
    cfg = AppConfig(douyin_cookie="x")
    cfg.model.size = "turbo"
    cfg.model.compute_type = "int8_float16"
    cfg.model.beam_size = 1
    cfg.validate()


def test_validate_rejects_non_positive_max_items():
    cfg = AppConfig(douyin_cookie="x")
    cfg.fetch.max_items = 0
    with pytest.raises(InputError, match="max_items"):
        cfg.validate()
