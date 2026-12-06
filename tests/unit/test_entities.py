"""测试 entities.py - 6 个 entity + 状态机 + JSON 序列化."""

import json
import pytest
from datetime import datetime, timezone
from pathlib import Path

from dce_001.entities import (
    ProcessState, TaskStatus, FailureStage,
    Segment, MediaItem, TaskState, TaskResult,
    _item_to_dict, _item_from_dict,
)


def test_process_state_enum():
    assert ProcessState.PENDING.value == "PENDING"
    assert ProcessState.SUCCESS.value == "SUCCESS"
    assert ProcessState.FAILED.value == "FAILED"


def test_task_status_enum():
    assert TaskStatus.INIT.value == "INIT"
    assert TaskStatus.COMPLETED.value == "COMPLETED"
    assert TaskStatus.PARTIAL.value == "PARTIAL"


def test_segment_creation():
    s = Segment(start=0.0, end=3.5, text="hello world")
    assert s.start == 0.0
    assert s.end == 3.5
    assert s.text == "hello world"


def test_mediaitem_defaults():
    item = MediaItem(
        media_id="abc123",
        title="测试视频",
        publish_date=datetime(2024, 1, 1, 12, 0),
        like_count=100,
        comment_count=5,
        video_url="https://example.com/video.mp4",
    )
    assert item.process_state == ProcessState.PENDING
    assert item.error_class is None
    assert item.error_stage is None
    assert item.md_path is None


def test_taskstate_to_from_dict_roundtrip():
    state = TaskState(
        task_id="20260101-120000-abcd1234",
        sec_uid="MS4wLjABAAAA",
        items=[
            MediaItem(
                media_id="v1",
                title="v1 title",
                publish_date=datetime(2024, 1, 1),
                like_count=10,
                comment_count=1,
                video_url="https://x/v1.mp4",
            ),
        ],
        config_snapshot={"key": "value"},
    )
    state.started_at = datetime(2024, 1, 1, 12, 0, 0)
    d = state.to_dict()
    # JSON 可序列化
    json_str = json.dumps(d, ensure_ascii=False)
    assert "v1 title" in json_str

    # 反序列化
    restored = TaskState.from_dict(json.loads(json_str))
    assert restored.task_id == state.task_id
    assert restored.sec_uid == state.sec_uid
    assert len(restored.items) == 1
    assert restored.items[0].media_id == "v1"
    assert restored.config_snapshot == {"key": "value"}


def test_taskstate_schema_version_mismatch():
    with pytest.raises(ValueError, match="schema_version"):
        TaskState.from_dict({"schema_version": 99, "task_id": "x", "items": []})


def test_taskresult_success_rate():
    r = TaskResult(task_id="t", status=TaskStatus.COMPLETED, total=10, success=8, failed=2)
    assert r.success_rate == 0.8
    r0 = TaskResult(task_id="t", status=TaskStatus.INIT, total=0)
    assert r0.success_rate == 0.0


def test_item_to_from_dict_with_failure():
    item = MediaItem(
        media_id="v2",
        title="v2",
        publish_date=datetime(2024, 2, 1),
        like_count=5,
        comment_count=0,
        video_url="https://x/v2.mp4",
        process_state=ProcessState.FAILED,
        error_class="DATA_ERROR",
        error_stage=FailureStage.AUDIO,
        error_msg="CRC fail",
    )
    d = _item_to_dict(item)
    assert d["error_class"] == "DATA_ERROR"
    assert d["error_stage"] == "audio_decode"
    restored = _item_from_dict(d)
    assert restored.error_class == "DATA_ERROR"
    assert restored.error_stage == FailureStage.AUDIO
    assert restored.error_msg == "CRC fail"


def test_md_path_serialized_as_string():
    p = Path("v3.md")  # 单段路径, 跨平台不转 slash
    item = MediaItem(
        media_id="v3",
        title="v3",
        publish_date=datetime(2024, 3, 1),
        like_count=1,
        comment_count=0,
        video_url="https://x/v3.mp4",
        process_state=ProcessState.SUCCESS,
        md_path=p,
    )
    d = _item_to_dict(item)
    assert d["md_path"] == str(p)
    restored = _item_from_dict(d)
    assert restored.md_path == p
