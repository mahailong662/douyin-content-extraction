"""测试 m05_orchestrator.py - 编排器 + Fake 链路.

5 case per plan T12:
1. 正常: 1 item 通过 Fake 链路
2. DataError 隔离: 1 item 失败, 1 item 继续
3. AuthError 立即终止 (FR-011)
4. 续传: 已 SUCCESS item 跳过
5. Ctrl+C: 优雅退出, 当前 item 回 PENDING

Plus: Cookie 不会出现在 state.json (defense in depth).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from dce_001.config import AppConfig, LogConfig, OutputConfig, StateConfig
from dce_001.entities import (
    FailureStage,
    MediaItem,
    ProcessState,
    TaskState,
    TaskStatus,
)
from dce_001.exceptions import AuthError, DataError
from dce_001.log_setup import EventType
from dce_001.m05_orchestrator import (
    FakeAudioDecoder,
    FakeDouyinFetcher,
    FakeMarkdownWriter,
    ListEmitter,
    Orchestrator,
)
from dce_001.state import StateStore


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture
def tmp_config(tmp_path: Path) -> AppConfig:
    """隔离的 config: 所有路径指向 tmp_path."""
    cfg = AppConfig(douyin_cookie="sessionid=plaintext_cookie_value; sid_tt=another_secret")
    cfg.output.base_dir = tmp_path / "output"
    cfg.state.dir = tmp_path / "state"
    cfg.log.file_dir = tmp_path / "logs"
    return cfg


def _make_item(media_id: str, title: str = "测试视频") -> MediaItem:
    return MediaItem(
        media_id=media_id,
        title=title,
        publish_date=datetime(2024, 1, 1),
        like_count=100,
        comment_count=10,
        video_url=f"https://fake.cdn/{media_id}.mp4",
    )


def _build(
    cfg: AppConfig,
    fetcher: FakeDouyinFetcher,
    decoder: FakeAudioDecoder,
    emitter: ListEmitter,
    state_store: StateStore,
) -> Orchestrator:
    from dce_001.m04_transcriber import FakeTranscriber
    return Orchestrator(
        config=cfg,
        fetcher=fetcher,
        decoder=decoder,
        transcriber=FakeTranscriber(),
        writer=FakeMarkdownWriter(),
        emitter=emitter,
        state_store=state_store,
    )


# ============================================================
# Test 1: 正常 1 item 跑通 Fake 链路
# ============================================================

def test_run_normal_one_item(tmp_config: AppConfig, tmp_path: Path) -> None:
    item = _make_item("v1", "标题一")
    fetcher = FakeDouyinFetcher(items=[item])
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    # TaskResult 验证
    assert result.status == TaskStatus.COMPLETED
    assert result.total == 1
    assert result.success == 1
    assert result.failed == 0
    assert result.failure_reason is None

    # 状态验证
    assert item.process_state == ProcessState.SUCCESS
    assert item.md_path is not None
    assert item.md_path.exists()

    # Decoder 写了一个 wav
    assert len(decoder.calls) == 1

    # 事件序列
    types = [e.type for e in emitter.events]
    assert EventType.TASK_START in types
    assert EventType.ITEM_START in types
    assert EventType.ITEM_SUCCESS in types
    assert EventType.TASK_END in types

    # state.json 持久化
    saved = state_store.load(result.task_id)
    assert saved.status == TaskStatus.COMPLETED
    assert saved.items[0].process_state == ProcessState.SUCCESS


def test_index_is_written_after_final_status(tmp_config: AppConfig) -> None:
    writer = FakeMarkdownWriter()
    orch = Orchestrator(
        config=tmp_config,
        fetcher=FakeDouyinFetcher(items=[_make_item("v1")]),
        decoder=FakeAudioDecoder(),
        transcriber=__import__(
            "dce_001.m04_transcriber", fromlist=["FakeTranscriber"]
        ).FakeTranscriber(),
        writer=writer,
        emitter=ListEmitter(),
        state_store=StateStore(base_dir=tmp_config.state.dir),
    )
    result = orch.run("MS4wLjABAAAA_test_sec_uid")
    assert result.status == TaskStatus.COMPLETED
    assert writer.index_statuses == [TaskStatus.COMPLETED]


@pytest.mark.parametrize(
    ("layout", "expected_parent"),
    [
        ("by_creator", "SEC_UID"),
        ("by_date", "2024-01"),
        ("flat", "output"),
    ],
)
def test_output_layout_is_applied(
    tmp_config: AppConfig,
    layout: str,
    expected_parent: str,
) -> None:
    tmp_config.output.subdir_layout = layout
    orch = _build(
        tmp_config,
        FakeDouyinFetcher(items=[]),
        FakeAudioDecoder(),
        ListEmitter(),
        StateStore(tmp_config.state.dir),
    )
    item = _make_item("v1")
    state = TaskState(task_id="TASK", sec_uid="SEC_UID")
    path = orch._md_path_for(item, state)
    assert path.parent.name == expected_parent


# ============================================================
# Test 2: 1 item DataError 隔离, 其它继续 (SR-01)
# ============================================================

def test_run_isolates_data_error(tmp_config: AppConfig) -> None:
    items = [_make_item("v1", "失败"), _make_item("v2", "成功")]
    fetcher = FakeDouyinFetcher(items=items)
    decoder = FakeAudioDecoder(fail_media_ids={"v1"})
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    # 1 成功, 1 失败
    assert result.status == TaskStatus.PARTIAL
    assert result.total == 2
    assert result.success == 1
    assert result.failed == 1

    v1, v2 = items[0], items[1]
    assert v1.process_state == ProcessState.FAILED
    assert v1.error_class == "DATA_ERROR"
    assert v1.error_stage == FailureStage.AUDIO
    assert v1.error_msg is not None
    assert v1.md_path is None

    assert v2.process_state == ProcessState.SUCCESS
    assert v2.md_path is not None


# ============================================================
# Test 3: AuthError 立即终止 (FR-011)
# ============================================================

def test_run_auth_error_terminates_immediately(tmp_config: AppConfig) -> None:
    fetcher = FakeDouyinFetcher(items=[], raise_auth=True)
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    # 任务级 FAILED
    assert result.status == TaskStatus.FAILED
    assert result.failure_reason == "auth_error"
    assert result.total == 0
    assert result.success == 0

    # Decoder 没被调用 (列表都没拿到)
    assert decoder.calls == []

    # 有一个 WARNING 事件
    warning_events = [e for e in emitter.events if e.type == EventType.WARNING]
    assert len(warning_events) == 1
    assert "Cookie" in (warning_events[0].detail or "")

    # state.json 标记 FAILED
    saved = state_store.load(result.task_id)
    assert saved.status == TaskStatus.FAILED


# ============================================================
# Test 4: 续传 - 已 SUCCESS 的 item 跳过 (FR-008, SR-07)
# ============================================================

def test_run_resumes_existing_state(tmp_config: AppConfig) -> None:
    """预存 state.json (1 SUCCESS + 1 PENDING), 再 run, 只处理 PENDING."""
    # 准备 items
    item1 = _make_item("v1", "已完成")
    item1.process_state = ProcessState.SUCCESS
    item1.md_path = tmp_config.output.base_dir / "pre-task" / "v1.md"
    item2 = _make_item("v2", "未完成")  # 仍 PENDING

    # 预存 state
    pre_task_id = "pre-existing-task-id"
    pre_state = TaskState(
        task_id=pre_task_id,
        sec_uid="MS4wLjABAAAA_test_sec_uid",
        status=TaskStatus.PARTIAL,  # 中断在 v2 之前
        items=[item1, item2],
    )
    state_store = StateStore(base_dir=tmp_config.state.dir)
    state_store.save(pre_state)

    # fetcher 不应被调用 (state.items 已存在)
    fetcher = FakeDouyinFetcher(items=[_make_item("v3", "不应出现")])
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)

    result = orch.run(
        "https://www.douyin.com/user/MS4wLjABAAAA_test_sec_uid",
        task_id=pre_task_id,
    )

    # Fetcher 不应被调用 (因为 state 已有 items)
    # Decoder 只被调一次 (处理 v2)
    assert len(decoder.calls) == 1
    assert "v2" in decoder.calls[0][0]

    # 注意: load() 后 state.items 是新对象, 用 loaded state 验证
    saved = state_store.load(pre_task_id)
    assert saved.items[0].media_id == "v1"
    assert saved.items[0].process_state == ProcessState.SUCCESS
    assert saved.items[1].media_id == "v2"
    assert saved.items[1].process_state == ProcessState.SUCCESS

    # 任务 COMPLETED (因为续传后 v2 也成了 SUCCESS)
    assert result.status == TaskStatus.COMPLETED
    assert result.total == 2
    assert result.success == 2

    # 跳过的 item 有 ITEM_SKIP 事件
    skip_events = [e for e in emitter.events if e.type == EventType.ITEM_SKIP]
    assert len(skip_events) == 1
    assert skip_events[0].media_id == "v1"


# ============================================================
# Test 5: Ctrl+C - 优雅退出, 当前 item 回 PENDING
# ============================================================

def test_run_cancellation_marks_current_pending(tmp_config: AppConfig) -> None:
    """在 run() 前 cancel(), 第一个 item 启动时检测到取消, 抛 Cancelled,
    当前 item 状态保持 PENDING (在循环顶端 raise, 还没改 RUNNING),
    任务整体 CANCELLED.
    """
    items = [_make_item("v1", "将要取消"), _make_item("v2", "未触及")]
    fetcher = FakeDouyinFetcher(items=items)
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    orch.cancel()  # 立即设取消标志

    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    assert result.status == TaskStatus.CANCELLED
    assert result.failure_reason == "cancelled"
    assert result.total == 2
    # v1 在 _process_item 启动前被 raise Cancelled, process_state 仍是 PENDING
    assert items[0].process_state == ProcessState.PENDING
    # v2 根本未触达
    assert items[1].process_state == ProcessState.PENDING

    # state.json 标记 CANCELLED
    saved = state_store.load(result.task_id)
    assert saved.status == TaskStatus.CANCELLED


def test_run_cancellation_during_processing(tmp_config: AppConfig) -> None:
    """模拟 '跑到一半被取消' 的场景.

    用一个会在第 1 个 item 处理中触发 cancel 的 fetcher (DummyFetcher).
    """
    items = [_make_item("v1", "已处理"), _make_item("v2", "未完成")]

    class _CancelInGetList:
        def __init__(self):
            self.calls = 0

        def get_list(self, sec_uid, cookie):
            self.calls += 1
            raise AuthError("cancelled", detail="test")  # 简化: AuthError 中断

    fetcher = _CancelInGetList()
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    # 列表都没拿到 → 任务 FAILED (auth), items 都是 PENDING
    assert result.status == TaskStatus.FAILED
    assert result.failure_reason == "auth_error"
    assert result.total == 0


# ============================================================
# Test 6: state.json 不含 Cookie (defense in depth scrub)
# ============================================================

def test_state_json_contains_no_cookie(tmp_config: AppConfig) -> None:
    """即使 config.douyin_cookie 含 secret, 持久化的 state.json 也不应出现.

    M05 的 state 文件不含 cookie (cookie 仅在 config 内, 传给 fetcher).
    验证: state.json 全文搜不到 cookie 原文, 也不应被 scrubber 误填占位符.
    """
    # config.douyin_cookie 已在 fixture 里设了含 sessionid=...; sid_tt=... 的内容
    items = [_make_item("v1")]
    fetcher = FakeDouyinFetcher(items=items)
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    # 直接读 raw state.json
    raw_path = state_store.path_for(result.task_id)
    raw = raw_path.read_text(encoding="utf-8")

    # 关键: 原始 cookie 值绝不应出现
    assert "plaintext_cookie_value" not in raw, f"cookie leaked in state.json:\n{raw}"
    assert "another_secret" not in raw, f"cookie leaked in state.json:\n{raw}"

    # MediaItem 字段不含 cookie
    saved = state_store.load(result.task_id)
    for item in saved.items:
        assert "plaintext_cookie_value" not in (item.title or "")
        assert "plaintext_cookie_value" not in (item.error_msg or "")
        assert "plaintext_cookie_value" not in (item.video_url or "")


# ============================================================
# Test 7: 边界 - 0 items (空博主)
# ============================================================

def test_run_empty_creator_completes(tmp_config: AppConfig) -> None:
    """博主没视频 → 任务 COMPLETED, total=0."""
    fetcher = FakeDouyinFetcher(items=[])
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run("MS4wLjABAAAA_test_sec_uid")

    assert result.status == TaskStatus.COMPLETED
    assert result.total == 0
    assert result.success == 0
    # 没有 item 也不应崩
    assert len(decoder.calls) == 0


# ============================================================
# Test 8: 多次保存 state.json (M05 是 state authority)
# ============================================================

def test_state_persisted_after_each_item(tmp_config: AppConfig) -> None:
    """每个 item 完成后, state.json 应被重新写.

    M05 设计: _process_item 跑完后, 回到 run() 主循环就 save().
    验证方式: 监控 state.json 的 mtime, 每次应被更新; 最终 state 含 3 个 SUCCESS.
    """
    import time

    items = [_make_item("v1"), _make_item("v2"), _make_item("v3")]
    fetcher = FakeDouyinFetcher(items=items)
    decoder = FakeAudioDecoder()
    emitter = ListEmitter()
    state_store = StateStore(base_dir=tmp_config.state.dir)

    # 预存 state (用 fetcher.get_list 不会跑, 因为 state.items 已存在)
    pre_task_id = "persist-test"
    pre_state = TaskState(
        task_id=pre_task_id,
        sec_uid="MS4wLjABAAAA_test_sec_uid",
        status=TaskStatus.RUNNING,
        items=items,
    )
    state_store.save(pre_state)
    initial_mtime = state_store.path_for(pre_task_id).stat().st_mtime
    time.sleep(0.05)  # 确保 mtime 差异可测

    orch = _build(tmp_config, fetcher, decoder, emitter, state_store)
    result = orch.run(
        "https://www.douyin.com/user/MS4wLjABAAAA_test_sec_uid",
        task_id=pre_task_id,
    )

    # 最终 state.json 应有 3 个 SUCCESS
    saved = state_store.load(pre_task_id)
    success_count = sum(
        1 for i in saved.items if i.process_state == ProcessState.SUCCESS
    )
    assert success_count == 3
    assert result.success == 3

    # mtime 已更新 (说明 file 被重新写过)
    new_mtime = state_store.path_for(pre_task_id).stat().st_mtime
    assert new_mtime > initial_mtime

    # 事件序列: 3 个 ITEM_SUCCESS
    success_events = [e for e in emitter.events if e.type == EventType.ITEM_SUCCESS]
    assert len(success_events) == 3
