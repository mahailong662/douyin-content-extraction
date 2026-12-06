"""M05 - 编排器 (Orchestrator).

编排 M01/M02/M03/M04/M06/M07, 维护 task state, 实现:
- 错误隔离 (SR-01): 单 item 失败不中断整批
- AuthError 立即终止 (FR-011)
- 断点续传 (FR-008, SR-07): 已 SUCCESS 的 item 跳过
- SIGINT 优雅退出 (Cancelled): 当前 item 回 PENDING, 状态 flush
- Secret defense in depth: 写 state.json 前 scrub (由 StateStore.save 完成)

依赖 4 个可注入的 protocol, MVP 用 Fake 实现. 详见 component spec M05.
"""

from __future__ import annotations

import logging
import signal
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Protocol

from . import m01_url_parser, m03_audio_decoder
from .config import AppConfig
from .entities import (
    FailureStage,
    MediaItem,
    ProcessState,
    TaskResult,
    TaskState,
    TaskStatus,
)
from .exceptions import (
    AuthError,
    Cancelled,
    DataError,
    DCEError,
    ExternalError,
    InternalError,
    ResourceError,
)
from .m07_progress import ConsoleProgressEmitter, EventType, ProgressEvent
from .state import StateStore, new_task_id


# ============================================================
# Protocols (DI 接口)
# ============================================================

class DouyinFetcher(Protocol):
    """M02 fetcher 协议."""

    def get_list(self, sec_uid: str, cookie: str) -> List[MediaItem]:
        ...


class AudioDecoder(Protocol):
    """M03 协议 (PyAV 实现)."""

    def download(self, video_url: str, out_path: Path) -> Path:
        ...


class Transcriber(Protocol):
    """M04 协议 (FakeTranscriber / FasterWhisperTranscriber)."""

    def transcribe(self, wav_path, *, model_size: str = "small") -> List:
        ...


class MarkdownWriter(Protocol):
    """M06 协议."""

    def write(self, meta: MediaItem, segments: list, out_path: Path) -> Path:
        ...

    def write_index(self, state: TaskState, out_path: Path) -> Path:
        ...


class ProgressEmitter(Protocol):
    """M07 协议 (ConsoleProgressEmitter)."""

    def emit(self, event: ProgressEvent) -> None:
        ...

    def finish(self) -> None:
        ...


# ============================================================
# Fake 实现 (测试用)
# ============================================================

class FakeDouyinFetcher:
    """M02 测试替身.

    - items: 模拟的视频列表
    - raise_auth / raise_external: 用于触发 AuthError / ExternalError
    """

    def __init__(
        self,
        items: Optional[List[MediaItem]] = None,
        *,
        raise_auth: bool = False,
        raise_external: bool = False,
    ) -> None:
        self.items = items or []
        self.raise_auth = raise_auth
        self.raise_external = raise_external

    def get_list(self, sec_uid: str, cookie: str) -> List[MediaItem]:
        if self.raise_auth:
            raise AuthError("fake_cookie_invalid", detail="FakeDouyinFetcher")
        if self.raise_external:
            raise ExternalError("fake_network_error", detail="FakeDouyinFetcher")
        return list(self.items)


class FakeAudioDecoder:
    """M03 测试替身.

    - 写 200 字节 mock wav (FakeTranscriber 只需 > 100 字节)
    - fail_media_ids: 这些 video_url 抛 DataError
    """

    def __init__(self, fail_media_ids: Optional[set] = None) -> None:
        self.fail_for = fail_media_ids or set()
        self.calls: list = []

    def download(self, video_url: str, out_path: Path) -> Path:
        self.calls.append((video_url, out_path))
        # 从 video_url 末尾推断 media_id (如 .../v1.mp4)
        media_id = Path(video_url).stem
        if media_id in self.fail_for:
            raise DataError("fake_decode_fail", detail=f"media_id={media_id}")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # 写 200 字节 mock (FakeTranscriber 只查 size > 100)
        with out_path.open("wb") as f:
            f.write(b"RIFF" + b"\x00" * 196)
        return out_path


class FakeMarkdownWriter:
    """M06 测试替身."""

    def __init__(self) -> None:
        self.calls: list = []
        self.index_statuses: list = []

    def write(self, meta: MediaItem, segments: list, out_path: Path) -> Path:
        self.calls.append((meta.media_id, out_path))
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            f"# {meta.title}\n\n## 逐字稿\n\n{segments[0].text if segments else ''}\n",
            encoding="utf-8",
        )
        return out_path

    def write_index(self, state: TaskState, out_path: Path) -> Path:
        self.index_statuses.append(state.status)
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            f"# Index {state.task_id}\n",
            encoding="utf-8",
        )
        return out_path


class ListEmitter:
    """M07 测试替身: 收集事件到 list."""

    def __init__(self) -> None:
        self.events: List[ProgressEvent] = []

    def emit(self, event: ProgressEvent) -> None:
        self.events.append(event)

    def finish(self) -> None:
        pass


# ============================================================
# Orchestrator
# ============================================================

class Orchestrator:
    """主编排器.

    用法:
        orch = Orchestrator(config, fetcher, decoder, transcriber, writer, emitter)
        result = orch.run("https://www.douyin.com/user/<sec_uid>")
    """

    def __init__(
        self,
        config: AppConfig,
        fetcher: DouyinFetcher,
        decoder: AudioDecoder,
        transcriber: Transcriber,
        writer: MarkdownWriter,
        emitter: ProgressEmitter,
        state_store: Optional[StateStore] = None,
    ) -> None:
        self.config = config
        self.fetcher = fetcher
        self.decoder = decoder
        self.transcriber = transcriber
        self.writer = writer
        self.emitter = emitter
        self.state_store = state_store or StateStore(config.state.dir)
        self._cancelled = False
        self._signal_installed = False
        self.logger = logging.getLogger("dce_001.m05")

    # -------- 信号处理 (CLI 用) --------

    def install_signal_handlers(self) -> None:
        """注册 SIGINT 处理器; 触发时设置 _cancelled 标志."""
        def handler(signum, frame):  # noqa: ARG001
            self._cancelled = True
            self.logger.info("收到 SIGINT, 准备优雅退出")
        try:
            signal.signal(signal.SIGINT, handler)
            self._signal_installed = True
        except (ValueError, OSError):
            # 非主线程或 Windows 限制; 静默忽略
            pass

    def cancel(self) -> None:
        """外部触发取消 (测试 / API 用)."""
        self._cancelled = True

    # -------- 主入口 --------

    def run(self, url: str, task_id: Optional[str] = None) -> TaskResult:
        """执行完整编排.

        流程: parse URL → load/create state → fetch list → process each item →
              write_index → 返回 TaskResult.
        """
        # 1. URL 解析
        sec_uid = m01_url_parser.parse(url)

        # 2. 加载或新建 task state
        if task_id and self.state_store.exists(task_id):
            state = self.state_store.load(task_id)
            self.logger.info(
                f"恢复任务 {task_id}: status={state.status.value}, "
                f"items={len(state.items)}"
            )
        else:
            task_id = task_id or new_task_id()
            state = TaskState(
                task_id=task_id,
                sec_uid=sec_uid,
                status=TaskStatus.RUNNING,
                started_at=datetime.now(),
                items=[],
            )

        state.status = TaskStatus.RUNNING
        if not state.started_at:
            state.started_at = datetime.now()
        self.state_store.save(state)

        # 3. 拉列表 (如尚未有 items)
        if not state.items:
            try:
                items = self.fetcher.get_list(sec_uid, self.config.douyin_cookie)
            except AuthError as e:
                return self._terminate_on_auth(state, e)
            except ExternalError as e:
                return self._terminate_on_external(state, e)
            state.items = items
            self.state_store.save(state)

        total = len(state.items)
        self.emitter.emit(ProgressEvent(
            type=EventType.TASK_START,
            task_id=state.task_id,
            total=total,
        ))

        # 4. 逐条处理
        try:
            for idx, item in enumerate(state.items, 1):
                if self._cancelled:
                    raise Cancelled("user_cancelled_via_signal")

                # 已终态: 跳过
                if item.process_state in (ProcessState.SUCCESS, ProcessState.SKIPPED):
                    self.emitter.emit(ProgressEvent(
                        type=EventType.ITEM_SKIP,
                        task_id=state.task_id,
                        current=idx, total=total,
                        media_id=item.media_id, title=item.title,
                        detail="already_done",
                    ))
                    continue

                # 已失败过: 不重试 (retry_count=0 default), 跳过
                if item.process_state == ProcessState.FAILED:
                    self.emitter.emit(ProgressEvent(
                        type=EventType.ITEM_SKIP,
                        task_id=state.task_id,
                        current=idx, total=total,
                        media_id=item.media_id, title=item.title,
                        detail="previously_failed",
                    ))
                    continue

                # 处理当前 item
                self._process_item(state, item, idx, total)

                # 每条后保存 state (defense in depth, M05 is state authority)
                self.state_store.save(state)

            # 5. 先确定并持久化任务终态，索引必须反映最终状态。
            state.finished_at = datetime.now()
            state.status = self._final_status(state)
            self.state_store.save(state)

            # 6. 写索引
            try:
                self.writer.write_index(state, self._index_path_for(state.task_id))
            except Exception as e:  # noqa: BLE001
                self.logger.warning(f"write_index 失败: {type(e).__name__}: {e}")

            # 7. 任务收尾事件
            self.emitter.emit(ProgressEvent(
                type=EventType.TASK_END,
                task_id=state.task_id,
                current=sum(1 for i in state.items if i.process_state == ProcessState.SUCCESS),
                total=len(state.items),
            ))
            self.emitter.finish()
            return self._result_from_state(state)

        except Cancelled as e:
            return self._terminate_on_cancel(state, e)
        except Exception as e:  # noqa: BLE001
            # 兜底: 任何未捕获错误 → 任务 FAILED
            self.logger.exception("orchestrator 兜底失败")
            state.status = TaskStatus.FAILED
            state.finished_at = datetime.now()
            self.state_store.save(state)
            self.emitter.finish()
            return TaskResult(
                task_id=state.task_id,
                status=TaskStatus.FAILED,
                failure_reason=f"unexpected: {type(e).__name__}",
            )

    # -------- 单 item 处理 --------

    def _process_item(
        self,
        state: TaskState,
        item: MediaItem,
        idx: int,
        total: int,
    ) -> None:
        item.process_state = ProcessState.RUNNING
        self.state_store.save(state)
        self.emitter.emit(ProgressEvent(
            type=EventType.ITEM_START,
            task_id=state.task_id,
            current=idx, total=total,
            media_id=item.media_id, title=item.title,
        ))

        try:
            with tempfile.TemporaryDirectory() as td:
                wav_path = Path(td) / f"{item.media_id}.wav"

                # M03 download
                stage_started = time.perf_counter()
                self.logger.info(f"item {item.media_id} stage=M03 start")
                try:
                    self.decoder.download(item.video_url, wav_path)
                except (DataError, InternalError, ResourceError) as e:
                    self.logger.warning(
                        f"item {item.media_id} stage=M03 fail "
                        f"elapsed={time.perf_counter() - stage_started:.1f}s "
                        f"reason={e.reason}"
                    )
                    item.error_stage = FailureStage.AUDIO
                    raise
                self.logger.info(
                    f"item {item.media_id} stage=M03 finish "
                    f"elapsed={time.perf_counter() - stage_started:.1f}s"
                )

                # M04 transcribe
                stage_started = time.perf_counter()
                self.logger.info(f"item {item.media_id} stage=M04 start")
                try:
                    segments = self.transcriber.transcribe(
                        wav_path,
                        model_size=self.config.model.size,
                    )
                except (DataError, InternalError, ResourceError) as e:
                    self.logger.warning(
                        f"item {item.media_id} stage=M04 fail "
                        f"elapsed={time.perf_counter() - stage_started:.1f}s "
                        f"reason={e.reason}"
                    )
                    item.error_stage = FailureStage.TRANSCRIBE
                    raise
                self.logger.info(
                    f"item {item.media_id} stage=M04 finish "
                    f"elapsed={time.perf_counter() - stage_started:.1f}s"
                )

                # M06 write
                stage_started = time.perf_counter()
                self.logger.info(f"item {item.media_id} stage=M06 start")
                try:
                    md_path = self._md_path_for(item, state)
                    self.writer.write(item, segments, md_path)
                except (DataError, InternalError, ResourceError) as e:
                    self.logger.warning(
                        f"item {item.media_id} stage=M06 fail "
                        f"elapsed={time.perf_counter() - stage_started:.1f}s "
                        f"reason={e.reason}"
                    )
                    item.error_stage = FailureStage.WRITE
                    raise
                self.logger.info(
                    f"item {item.media_id} stage=M06 finish "
                    f"elapsed={time.perf_counter() - stage_started:.1f}s"
                )

                item.md_path = md_path
                item.process_state = ProcessState.SUCCESS
                self.emitter.emit(ProgressEvent(
                    type=EventType.ITEM_SUCCESS,
                    task_id=state.task_id,
                    current=idx, total=total,
                    media_id=item.media_id, title=item.title,
                ))

        except (DataError, InternalError, ResourceError) as e:
            self._mark_item_failed(state, item, e, idx, total)
        except ExternalError as e:
            # 网络错误: 也算 item 失败 (default 0 retry)
            item.error_stage = FailureStage.META
            self._mark_item_failed(state, item, e, idx, total)
        except AuthError as e:
            # 任务级: 抛上去让 run() 终止
            raise
        except Cancelled:
            item.process_state = ProcessState.PENDING
            raise

    def _mark_item_failed(
        self,
        state: TaskState,
        item: MediaItem,
        e: DCEError,
        idx: int,
        total: int,
    ) -> None:
        item.process_state = ProcessState.FAILED
        item.error_class = e.code
        if not item.error_stage:
            item.error_stage = FailureStage.META
        # 截断 msg
        detail = e.detail or ""
        item.error_msg = f"{e.reason}: {detail}"[:200]
        self.logger.warning(
            f"item {item.media_id} failed: {e.code}: {e.reason} ({detail})"
        )
        self.emitter.emit(ProgressEvent(
            type=EventType.ITEM_FAIL,
            task_id=state.task_id,
            current=idx, total=total,
            media_id=item.media_id, title=item.title,
            detail=item.error_msg,
        ))

    # -------- 终止路径 --------

    def _terminate_on_auth(self, state: TaskState, e: AuthError) -> TaskResult:
        state.status = TaskStatus.FAILED
        state.finished_at = datetime.now()
        # 把错误记录到 failure_reason
        state.config_snapshot["_last_error"] = f"AUTH: {e.reason}"
        self.state_store.save(state)
        self.emitter.emit(ProgressEvent(
            type=EventType.WARNING,
            task_id=state.task_id,
            detail="Cookie 失效, 任务终止 (FR-011)",
        ))
        self.emitter.finish()
        return TaskResult(
            task_id=state.task_id,
            status=TaskStatus.FAILED,
            failure_reason="auth_error",
        )

    def _terminate_on_external(
        self,
        state: TaskState,
        e: ExternalError,
    ) -> TaskResult:
        state.status = TaskStatus.FAILED
        state.finished_at = datetime.now()
        self.state_store.save(state)
        self.emitter.emit(ProgressEvent(
            type=EventType.WARNING,
            task_id=state.task_id,
            detail=f"网络错误: {e.reason}",
        ))
        self.emitter.finish()
        return TaskResult(
            task_id=state.task_id,
            status=TaskStatus.FAILED,
            failure_reason=f"external: {e.reason}",
        )

    def _terminate_on_cancel(
        self,
        state: TaskState,
        e: Cancelled,
    ) -> TaskResult:
        # 当前未完成 item 已在 _process_item 中回 PENDING
        state.status = TaskStatus.CANCELLED
        state.finished_at = datetime.now()
        self.state_store.save(state)
        self.emitter.finish()
        return self._result_from_state(state, reason="cancelled")

    # -------- helpers --------

    def _md_path_for(self, item: MediaItem, state: TaskState) -> Path:
        layout = self.config.output.subdir_layout
        if layout == "flat":
            folder = self.config.output.base_dir
        elif layout == "by_date":
            folder = (
                self.config.output.base_dir
                / item.publish_date.strftime("%Y-%m")
            )
        else:  # by_creator
            folder = self.config.output.base_dir / state.sec_uid
        return folder / f"{item.media_id}.md"

    def _index_path_for(self, task_id: str) -> Path:
        return self.config.output.base_dir / task_id / "task_index.md"

    def _final_status(self, state: TaskState) -> TaskStatus:
        if not state.items:
            return TaskStatus.COMPLETED
        success = sum(1 for i in state.items if i.process_state == ProcessState.SUCCESS)
        if success == len(state.items):
            return TaskStatus.COMPLETED
        if success > 0:
            return TaskStatus.PARTIAL
        return TaskStatus.FAILED

    def _result_from_state(
        self,
        state: TaskState,
        reason: Optional[str] = None,
    ) -> TaskResult:
        return TaskResult(
            task_id=state.task_id,
            status=state.status,
            total=len(state.items),
            success=sum(1 for i in state.items if i.process_state == ProcessState.SUCCESS),
            failed=sum(1 for i in state.items if i.process_state == ProcessState.FAILED),
            skipped=sum(
                1 for i in state.items
                if i.process_state in (ProcessState.SKIPPED, ProcessState.PENDING)
            ),
            failure_reason=reason,
        )


__all__ = [
    "Orchestrator",
    "DouyinFetcher",
    "AudioDecoder",
    "Transcriber",
    "MarkdownWriter",
    "ProgressEmitter",
    "FakeDouyinFetcher",
    "FakeAudioDecoder",
    "FakeMarkdownWriter",
    "ListEmitter",
]
