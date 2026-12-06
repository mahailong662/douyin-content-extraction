"""日志 + 进度事件 (M07).

统一日志接口 + CLI 进度条 (\r 覆盖) + log 文件 + secret 脱敏.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, TextIO

from .secret_filter import scrub


# ============================================================
# ProgressEvent
# ============================================================

class EventType(str, Enum):
    """进度事件类型."""

    TASK_START = "TASK_START"
    ITEM_START = "ITEM_START"
    ITEM_SUCCESS = "ITEM_SUCCESS"
    ITEM_FAIL = "ITEM_FAIL"
    ITEM_SKIP = "ITEM_SKIP"
    TASK_END = "TASK_END"
    WARNING = "WARNING"  # 警告 (如降级, AuthError)


@dataclass
class ProgressEvent:
    """进度事件 (M07 输入)."""

    type: EventType
    task_id: str
    current: int = 0  # 当前 N
    total: int = 0  # 总 N
    media_id: Optional[str] = None
    title: Optional[str] = None  # 截断到 40 字符
    detail: Optional[str] = None  # 失败 stage / 警告原因
    timestamp: datetime = None  # type: ignore

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()
        if self.title and len(self.title) > 40:
            self.title = self.title[:37] + "..."


# ============================================================
# Logger 配置
# ============================================================

_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_LOG_FORMAT_FILE = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def setup_logger(name: str = "dce_001", level: str = "INFO", log_file: Optional[Path] = None) -> logging.Logger:
    """配置 logger.

    - stdout: INFO+
    - file (optional): 同级别, 含 secret scrub (handler 自身处理)
    """
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()  # 防止重复

    formatter = logging.Formatter(_LOG_FORMAT)

    # stdout handler
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(_EncodingSafeFormatter(_LOG_FORMAT, sys.stdout))
    logger.addHandler(stdout_handler)

    # file handler
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.addFilter(_SecretScrubFilter())  # 兜底
        logger.addHandler(file_handler)

    return logger


class _SecretScrubFilter(logging.Filter):
    """日志 filter, 写入文件前脱敏 secret (defense in depth)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = scrub(record.msg)
            if record.args:
                record.args = tuple(scrub(str(a)) for a in record.args)
        except Exception:
            pass  # filter 不应抛
        return True


class _EncodingSafeFormatter(logging.Formatter):
    """Keep legacy Windows console encodings from crashing on emoji."""

    def __init__(self, fmt: str, stream: TextIO) -> None:
        super().__init__(fmt)
        self.stream = stream

    def format(self, record: logging.LogRecord) -> str:
        return _safe_for_stream(super().format(record), self.stream)


# ============================================================
# 进度 Emitter
# ============================================================

class ConsoleProgressEmitter:
    """CLI 进度发射器: 单行覆盖 + 落日志.

    用法:
        emitter = ConsoleProgressEmitter(logger)
        emitter.emit(ProgressEvent(EventType.ITEM_SUCCESS, ...))
    """

    def __init__(self, logger: logging.Logger, file: Optional[TextIO] = None) -> None:
        self.logger = logger
        self.file = file or sys.stdout
        self._last_was_progress = False

    def emit(self, event: ProgressEvent) -> None:
        # event.detail 来自外部依赖，stdout 与 file 两条路径都必须先脱敏。
        msg = scrub(self._format(event))
        if event.type in (EventType.ITEM_SUCCESS, EventType.ITEM_FAIL, EventType.ITEM_SKIP, EventType.ITEM_START):
            # 进度行: 同行覆盖
            self._print(f"\r{msg}", end="", flush=True)
            self._last_was_progress = True
        else:
            # 任务级: 换行
            if self._last_was_progress:
                self._print("")  # 结束上一行
                self._last_was_progress = False
            self._print(msg, flush=True)
        # 同时写日志 (file handler 已脱敏)
        self.logger.info(f"[{event.type.value}] {msg}")

    def finish(self) -> None:
        """结束进度行 (避免下次 print 在同行)."""
        if self._last_was_progress:
            self._print("")
            self._last_was_progress = False

    def _print(self, value: str, *, end: str = "\n", flush: bool = False) -> None:
        """Print without allowing an unsupported title character to stop a task."""
        print(
            _safe_for_stream(value, self.file),
            end=end,
            flush=flush,
            file=self.file,
        )

    def _format(self, e: ProgressEvent) -> str:
        if e.type == EventType.TASK_START:
            return f"开始任务 {e.task_id[:8]}... ({e.total} 视频)"
        if e.type == EventType.TASK_END:
            return f"任务结束: {e.current}/{e.total} 成功 ({e.current}/{e.total})"
        if e.type == EventType.ITEM_START:
            return f"[{e.current}/{e.total}] ... {e.title or e.media_id}"
        if e.type == EventType.ITEM_SUCCESS:
            return f"[{e.current}/{e.total}] OK {e.title or e.media_id}"
        if e.type == EventType.ITEM_FAIL:
            return f"[{e.current}/{e.total}] FAIL {e.title or e.media_id} ({e.detail or 'fail'})"
        if e.type == EventType.ITEM_SKIP:
            return f"[{e.current}/{e.total}] SKIP {e.title or e.media_id} (跳过)"
        if e.type == EventType.WARNING:
            return f"WARNING {e.detail or 'warning'}"
        return f"[{e.type.value}] {e.detail or ''}"


def _safe_for_stream(value: str, stream: TextIO) -> str:
    encoding = getattr(stream, "encoding", None)
    if not encoding:
        return value
    try:
        value.encode(encoding)
        return value
    except (UnicodeEncodeError, LookupError):
        return value.encode(encoding, errors="replace").decode(
            encoding,
            errors="replace",
        )


__all__ = [
    "EventType",
    "ProgressEvent",
    "setup_logger",
    "ConsoleProgressEmitter",
]
