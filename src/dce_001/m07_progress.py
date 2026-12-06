"""M07 - 进度与日志适配层。

保留 ``log_setup`` 中已验证的控制台实现，并补充文件及组合发射器。
所有输出在写入前统一经过 secret scrub。
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .log_setup import (
    ConsoleProgressEmitter,
    EventType,
    ProgressEvent,
    setup_logger,
)
from .secret_filter import scrub


class LogProgressEmitter:
    """把结构化进度事件逐行追加到 UTF-8 日志文件."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def emit(self, event: ProgressEvent) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            title = event.title or event.media_id or ""
            detail = event.detail or ""
            line = (
                f"{event.timestamp.isoformat()} [{event.type.value}] "
                f"{event.task_id} {event.current}/{event.total} "
                f"{title} {detail}"
            ).rstrip()
            with self.path.open("a", encoding="utf-8", newline="") as stream:
                stream.write(scrub(line) + "\n")
                stream.flush()
        except Exception:
            # M07 失败不得中断业务处理。
            return

    def finish(self) -> None:
        return


class CompositeProgressEmitter:
    """把同一事件发送给多个 emitter，单个输出失败不影响其余输出."""

    def __init__(self, emitters: Iterable[object]) -> None:
        self.emitters = list(emitters)

    def emit(self, event: ProgressEvent) -> None:
        for emitter in self.emitters:
            try:
                emitter.emit(event)
            except Exception:
                continue

    def finish(self) -> None:
        for emitter in self.emitters:
            try:
                emitter.finish()
            except Exception:
                continue


__all__ = [
    "EventType",
    "ProgressEvent",
    "setup_logger",
    "ConsoleProgressEmitter",
    "LogProgressEmitter",
    "CompositeProgressEmitter",
]
