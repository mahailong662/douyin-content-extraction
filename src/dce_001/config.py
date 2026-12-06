"""配置加载: config.toml + 环境变量 + .env 注入 Cookie.

优先级: .env > config.toml > 默认值.
Cookie 仅从 .env 读, 不进 config 对象外的任何路径.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# tomllib 是 Python 3.11+ 标准库, 我们用 tomli 兼容 3.9
try:
    import tomllib  # type: ignore
except ModuleNotFoundError:
    try:
        import tomli as tomllib  # type: ignore
    except ModuleNotFoundError:
        tomllib = None  # type: ignore


# ============================================================
# Config 数据类
# ============================================================

@dataclass
class ModelConfig:
    size: str = "small"  # tiny | base | small | medium | large-v3 | turbo
    device: str = "cuda"  # cuda | cpu
    compute_type: str = "float16"  # float16 | int8 | int8_float16
    path: Optional[Path] = None
    cuda_path: Optional[Path] = None
    vad_filter: bool = True
    beam_size: int = 5
    allow_cpu_fallback: bool = True


@dataclass
class FetchConfig:
    timeout_seconds: int = 30
    max_retries: int = 0
    max_items: Optional[int] = None


@dataclass
class OutputConfig:
    base_dir: Path = Path("./output")
    subdir_layout: str = "by_creator"  # by_creator | by_date | flat


@dataclass
class StateConfig:
    dir: Path = Path("./state")


@dataclass
class LogConfig:
    level: str = "INFO"
    file_dir: Path = Path("./logs")


@dataclass
class DeepSeekConfig:
    api_key: str = ""  # 从 .env 注入，不写入 config.toml
    model: str = "deepseek-chat"
    max_tokens: int = 800
    temperature: float = 0.7


@dataclass
class MonitorConfig:
    monitor_file: Path = Path("./state/monitors.json")
    seen_file: Path = Path("./state/seen_videos.json")
    # 只处理最近 N 天内发布的视频。够容忍漏跑一两天，
    # 又不会因为"未处理过"就把几个月前的历史视频全部拖下来转写。
    lookback_days: int = 3
    # 首次监控某博主（没有任何已处理记录）时，最多先处理几条，
    # 其余可见历史视频只登记为"已见"不处理（订阅从此刻开始）。
    first_run_limit: int = 1


@dataclass
class AppConfig:
    """聚合所有配置."""

    douyin_cookie: str = ""  # 必填, 启动时校验
    model: ModelConfig = field(default_factory=ModelConfig)
    fetch: FetchConfig = field(default_factory=FetchConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    state: StateConfig = field(default_factory=StateConfig)
    log: LogConfig = field(default_factory=LogConfig)
    deepseek: DeepSeekConfig = field(default_factory=DeepSeekConfig)
    monitor: MonitorConfig = field(default_factory=MonitorConfig)

    def validate(self) -> None:
        """启动时校验关键字段. 失败抛 InputError."""
        from .exceptions import InputError

        if not self.douyin_cookie:
            raise InputError(
                "DOUYIN_COOKIE 缺失",
                detail="在 .env 中填入 DOUYIN_COOKIE=<你的 cookie>",
            )
        if self.model.size not in (
            "tiny", "base", "small", "medium", "large-v3", "turbo"
        ):
            raise InputError(f"model.size 非法: {self.model.size}")
        if self.model.compute_type not in (
            "float16", "int8", "int8_float16", "float32"
        ):
            raise InputError(f"model.compute_type 非法: {self.model.compute_type}")
        if self.model.device not in ("cuda", "cpu"):
            raise InputError(f"model.device 非法: {self.model.device}")
        if self.model.path is not None and not self.model.path.is_dir():
            raise InputError("model.path 不存在", detail=str(self.model.path))
        if self.model.beam_size <= 0:
            raise InputError("model.beam_size 必须为正整数")
        if self.output.subdir_layout not in ("by_creator", "by_date", "flat"):
            raise InputError(f"output.subdir_layout 非法: {self.output.subdir_layout}")
        if self.fetch.max_items is not None and self.fetch.max_items <= 0:
            raise InputError("fetch.max_items 必须为正整数")


# ============================================================
# 加载
# ============================================================

def load_config(
    config_path: Optional[Path] = None,
    env_path: Optional[Path] = None,
) -> AppConfig:
    """加载配置.

    顺序: 默认值 <- config.toml <- 环境变量/ .env (env 覆盖 file)
    """
    config = AppConfig()

    # 1. config.toml (如有)
    if config_path is None:
        config_path = Path(os.environ.get("DCE_CONFIG", "./config.toml"))
    if config_path.exists() and tomllib is not None:
        with config_path.open("rb") as f:
            data = tomllib.load(f)
        _apply_toml(config, data)
    elif config_path.exists() and tomllib is None:
        print("⚠ 缺少 tomli; 跳过 config.toml 加载 (Python < 3.11)", file=sys.stderr)

    # 2. .env (如存在, 用 python-dotenv)
    if env_path is None:
        env_path = Path(".env")
    if env_path.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(env_path, override=False)  # 不覆盖已有
        except ImportError:
            print("⚠ 缺少 python-dotenv; 跳过 .env 加载", file=sys.stderr)

    # 3. 环境变量 (最高优先级, 但仅 override 明确存在的)
    if cookie := os.environ.get("DOUYIN_COOKIE"):
        config.douyin_cookie = cookie
    if size := os.environ.get("WHISPER_MODEL_SIZE"):
        config.model.size = size
    if device := os.environ.get("WHISPER_DEVICE"):
        config.model.device = device
    if model_path := os.environ.get("WHISPER_MODEL_PATH"):
        config.model.path = Path(model_path)
    if cuda_path := os.environ.get("DCE_CUDA_PATH"):
        config.model.cuda_path = Path(cuda_path)
    if out := os.environ.get("OUTPUT_DIR"):
        config.output.base_dir = Path(out)

    # 4. DeepSeek (仅从环境变量)
    if deepseek_key := os.environ.get("DEEPSEEK_API_KEY"):
        config.deepseek.api_key = deepseek_key

    return config


def _apply_toml(config: AppConfig, data: dict) -> None:
    """把 toml 字段塞进 config."""
    if "model" in data:
        for k, v in data["model"].items():
            if hasattr(config.model, k):
                if k in ("path", "cuda_path") and isinstance(v, str):
                    v = Path(v)
                setattr(config.model, k, v)
    if "fetch" in data:
        for k, v in data["fetch"].items():
            if hasattr(config.fetch, k):
                setattr(config.fetch, k, v)
    if "output" in data:
        for k, v in data["output"].items():
            if hasattr(config.output, k):
                # path 字段转 Path
                if k == "base_dir" and isinstance(v, str):
                    v = Path(v)
                setattr(config.output, k, v)
    if "state" in data:
        for k, v in data["state"].items():
            if hasattr(config.state, k):
                if k == "dir" and isinstance(v, str):
                    v = Path(v)
                setattr(config.state, k, v)
    if "log" in data:
        for k, v in data["log"].items():
            if hasattr(config.log, k):
                if k == "file_dir" and isinstance(v, str):
                    v = Path(v)
                setattr(config.log, k, v)
    if "deepseek" in data:
        for k, v in data["deepseek"].items():
            if hasattr(config.deepseek, k) and k != "api_key":
                setattr(config.deepseek, k, v)
    if "monitor" in data:
        for k, v in data["monitor"].items():
            if hasattr(config.monitor, k):
                if k in ("monitor_file", "seen_file") and isinstance(v, str):
                    v = Path(v)
                setattr(config.monitor, k, v)


__all__ = ["AppConfig", "load_config", "ModelConfig", "FetchConfig", "OutputConfig", "StateConfig", "LogConfig", "DeepSeekConfig", "MonitorConfig"]
