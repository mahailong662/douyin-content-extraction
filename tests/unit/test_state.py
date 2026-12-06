"""测试 state.py - 状态文件读写 + 原子写 + secret scrub 兜底."""

import json
import os
import pytest
import tempfile
from datetime import datetime
from pathlib import Path

from dce_001.entities import TaskState, MediaItem, ProcessState, TaskStatus
from dce_001.state import StateStore, new_task_id, SCHEMA_VERSION


@pytest.fixture
def tmp_state_dir(tmp_path):
    """隔离的 state 目录."""
    return StateStore(base_dir=tmp_path / "state")


def _make_state(task_id: str = "test-task-001") -> TaskState:
    return TaskState(
        task_id=task_id,
        sec_uid="MS4wLjABAAAA",
        items=[
            MediaItem(
                media_id="v1",
                title="测试",
                publish_date=datetime(2024, 1, 1),
                like_count=10,
                comment_count=1,
                video_url="https://x/v1.mp4",
            ),
        ],
    )


def test_new_task_id_format():
    tid = new_task_id()
    # 形如 20260726-150000-abcd1234
    parts = tid.split("-")
    assert len(parts) == 3
    assert len(parts[0]) == 8  # YYYYMMDD
    assert len(parts[1]) == 6  # HHMMSS
    assert len(parts[2]) == 8  # hex


def test_path_for(tmp_state_dir):
    p = tmp_state_dir.path_for("abc")
    assert p.name == "abc.json"
    assert p.parent.name == "state"


def test_exists_false_for_new(tmp_state_dir):
    assert tmp_state_dir.exists("nonexistent") is False


def test_save_and_load_roundtrip(tmp_state_dir):
    s = _make_state("round-trip")
    tmp_state_dir.save(s)
    assert tmp_state_dir.exists("round-trip")
    loaded = tmp_state_dir.load("round-trip")
    assert loaded.task_id == "round-trip"
    assert loaded.sec_uid == "MS4wLjABAAAA"
    assert len(loaded.items) == 1
    assert loaded.items[0].media_id == "v1"


def test_load_raises_for_missing(tmp_state_dir):
    with pytest.raises(FileNotFoundError):
        tmp_state_dir.load("nonexistent")


def test_atomic_write_no_leftover_tmp(tmp_state_dir):
    """save 后不应残留 .tmp 文件."""
    s = _make_state("atomic")
    tmp_state_dir.save(s)
    tmp_files = list(tmp_state_dir.base_dir.glob("*.tmp"))
    assert tmp_files == [], f"found leftover tmp files: {tmp_files}"


def test_secret_in_state_is_scrubbed(tmp_state_dir):
    """即使 MediaItem.video_url 含 cookie 形式, 写入文件时也应脱敏.

    注: M05 入口处也会过滤, 但 state.py 自身要 defense in depth.
    """
    s = TaskState(
        task_id="sec-test",
        sec_uid="MS4wLjABAAAA",
        items=[],
    )
    # 直接构造一个含 secret 的 state 场景
    s.config_snapshot = {"raw_cookie": "sessionid=secretvalue; sid_tt=anothervalue"}
    tmp_state_dir.save(s)

    # 读原始文件, 确认无 secret 原文
    raw = tmp_state_dir.path_for("sec-test").read_text(encoding="utf-8")
    assert "secretvalue" not in raw
    assert "anothervalue" not in raw
    assert "sessionid=***" in raw


def test_list_tasks_returns_most_recent_first(tmp_state_dir):
    import time
    tmp_state_dir.save(_make_state("task-a"))
    time.sleep(0.01)
    tmp_state_dir.save(_make_state("task-b"))
    time.sleep(0.01)
    tmp_state_dir.save(_make_state("task-c"))
    tasks = tmp_state_dir.list_tasks()
    assert tasks[0] == "task-c"
    assert tasks[-1] == "task-a"


def test_concurrent_save_no_corruption(tmp_state_dir):
    """连续多次 save, 文件始终能正常读."""
    s = _make_state("durability")
    for i in range(10):
        s.items[0].title = f"v{i}"
        s.items[0].like_count = i * 100
        tmp_state_dir.save(s)
    loaded = tmp_state_dir.load("durability")
    assert loaded.items[0].title == "v9"
    assert loaded.items[0].like_count == 900


def test_state_file_is_valid_json(tmp_state_dir):
    s = _make_state("json-valid")
    tmp_state_dir.save(s)
    raw = tmp_state_dir.path_for("json-valid").read_text(encoding="utf-8")
    parsed = json.loads(raw)  # 不抛 = valid JSON
    assert parsed["task_id"] == "json-valid"
    assert parsed["schema_version"] == SCHEMA_VERSION


def test_latest_for_returns_latest_matching_resumable(tmp_state_dir):
    old = _make_state("old")
    old.sec_uid = "CREATOR"
    old.status = TaskStatus.RUNNING
    tmp_state_dir.save(old)

    completed = _make_state("completed")
    completed.sec_uid = "CREATOR"
    completed.status = TaskStatus.COMPLETED
    tmp_state_dir.save(completed)

    assert tmp_state_dir.latest_for("CREATOR").task_id == "completed"
    assert (
        tmp_state_dir.latest_for("CREATOR", resumable_only=True).task_id
        == "old"
    )
    assert tmp_state_dir.latest_for("OTHER") is None
