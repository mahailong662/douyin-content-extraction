"""测试 M06 Markdown 生成 - 写一条 + 写索引."""

import re
from datetime import datetime
from pathlib import Path

import pytest

from dce_001.m06_markdown_writer import write, write_index, _fmt_ts, _escape_yaml_string
from dce_001.entities import (
    MediaItem, ProcessState, Segment, TaskState,
)


def test_fmt_ts():
    assert _fmt_ts(0) == "00:00:00"
    assert _fmt_ts(59) == "00:00:59"
    assert _fmt_ts(60) == "00:01:00"
    assert _fmt_ts(3600) == "01:00:00"
    assert _fmt_ts(3661) == "01:01:01"
    assert _fmt_ts(7325.7) == "02:02:05"  # 截断


def test_escape_yaml_string_plain():
    assert _escape_yaml_string("hello") == "hello"
    assert _escape_yaml_string("中文标题") == "中文标题"


def test_escape_yaml_string_with_colon():
    s = "key: value"
    out = _escape_yaml_string(s)
    assert out.startswith('"')
    assert out.endswith('"')


def test_escape_yaml_string_with_quote():
    s = 'has "quote" inside'
    out = _escape_yaml_string(s)
    assert '\\"quote\\"' in out


# ============================================================
# write() 测试
# ============================================================

def _make_meta(media_id: str = "v1", title: str = "测试视频") -> MediaItem:
    return MediaItem(
        media_id=media_id,
        title=title,
        publish_date=datetime(2024, 1, 15, 12, 30),
        like_count=100,
        comment_count=5,
        video_url="https://x/v1.mp4",
        process_state=ProcessState.SUCCESS,
        md_path=Path(f"output/{media_id}.md"),
    )


def test_write_creates_file_with_utf8_no_bom(tmp_path):
    out = tmp_path / "v1.md"
    write(_make_meta(), [Segment(0.0, 3.0, "hello")], out)
    assert out.exists()
    raw = out.read_bytes()
    # 无 BOM
    assert not raw.startswith(b"\xef\xbb\xbf"), f"file has BOM: {raw[:5]}"
    # 包含 UTF-8 中文
    text = raw.decode("utf-8")
    assert "测试视频" in text


def test_write_contains_frontmatter(tmp_path):
    out = tmp_path / "v1.md"
    write(_make_meta(), [Segment(0.0, 3.0, "hi")], out)
    text = out.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    assert "title:" in text
    assert "media_id: v1" in text
    assert "likes: 100" in text
    assert "comments: 5" in text
    assert "---" in text


def test_write_contains_metadata_table(tmp_path):
    out = tmp_path / "v1.md"
    write(_make_meta(), [Segment(0.0, 3.0, "hi")], out)
    text = out.read_text(encoding="utf-8")
    assert "| 字段 | 值 |" in text
    assert "| 发布日期 | 2024-01-15 |" in text


def test_write_merges_segments_into_one_continuous_paragraph(tmp_path):
    out = tmp_path / "v1.md"
    segments = [
        Segment(0.0, 3.0, "第一段"),
        Segment(3.5, 10.2, "第二段长一点"),
    ]
    write(_make_meta(), segments, out)
    text = out.read_text(encoding="utf-8")
    assert "## 语音转文字" in text
    assert "第一段，第二段长一点。" in text
    assert "### [00:" not in text


def test_write_creates_parent_directory(tmp_path):
    out = tmp_path / "deep" / "nested" / "v1.md"
    write(_make_meta(), [Segment(0.0, 1.0, "x")], out)
    assert out.exists()


def test_write_returns_path(tmp_path):
    out = tmp_path / "v1.md"
    result = write(_make_meta(), [Segment(0.0, 1.0, "x")], out)
    assert result == out


def test_write_handles_empty_segments(tmp_path):
    """空段列表仍生成非空文件 (含 frontmatter + 表格 + 段落标题)."""
    out = tmp_path / "v1.md"
    write(_make_meta(), [], out)
    text = out.read_text(encoding="utf-8")
    # 字节数 >= 200 (SR-04)
    assert out.stat().st_size >= 200
    assert "## 语音转文字" in text


def test_write_title_with_hash_gets_sanitized(tmp_path):
    """标题含 # 字符在 H1 行被清洗."""
    out = tmp_path / "v1.md"
    write(_make_meta(title="测试 # 视频"), [], out)
    text = out.read_text(encoding="utf-8")
    # H1 行不应含裸 #
    for line in text.splitlines():
        if line.startswith("# "):
            assert "#" not in line[2:]  # 仅 H1 后


# ============================================================
# write_index() 测试
# ============================================================

def test_write_index_contains_summary(tmp_path):
    state = TaskState(
        task_id="task-2024",
        sec_uid="MS4w",
        items=[
            MediaItem(media_id="v1", title="v1", publish_date=datetime(2024, 1, 1),
                       like_count=10, comment_count=1, video_url="x",
                       process_state=ProcessState.SUCCESS),
            MediaItem(media_id="v2", title="v2", publish_date=datetime(2024, 1, 2),
                       like_count=5, comment_count=0, video_url="x",
                       process_state=ProcessState.FAILED, error_class="DATA_ERROR",
                       error_stage=None, error_msg="audio corrupt"),
        ],
    )
    state.status.value  # ensure access
    state.status = state.status  # placeholder
    from dce_001.entities import TaskStatus
    state.status = TaskStatus.PARTIAL

    out = tmp_path / "index.md"
    write_index(state, out)
    text = out.read_text(encoding="utf-8")
    assert "**PARTIAL**" in text
    assert "总数: **2**" in text
    assert "成功 1" in text
    assert "失败 1" in text
    # 失败明细
    assert "## 失败明细" in text
    assert "audio corrupt" in text


def test_write_index_table_has_all_items(tmp_path):
    state = TaskState(
        task_id="task-1",
        sec_uid="MS4w",
        items=[
            MediaItem(media_id="v1", title="first video", publish_date=datetime(2024, 1, 1),
                       like_count=1, comment_count=0, video_url="x"),
            MediaItem(media_id="v2", title="second video", publish_date=datetime(2024, 1, 2),
                       like_count=2, comment_count=0, video_url="x"),
            MediaItem(media_id="v3", title="third video", publish_date=datetime(2024, 1, 3),
                       like_count=3, comment_count=0, video_url="x"),
        ],
    )
    from dce_001.entities import TaskStatus
    state.status = TaskStatus.COMPLETED

    out = tmp_path / "index.md"
    write_index(state, out)
    text = out.read_text(encoding="utf-8")
    assert "first video" in text
    assert "second video" in text
    assert "third video" in text


def test_write_index_no_failure_section_if_all_success(tmp_path):
    state = TaskState(
        task_id="task-1",
        sec_uid="MS4w",
        items=[
            MediaItem(media_id="v1", title="v1", publish_date=datetime(2024, 1, 1),
                       like_count=1, comment_count=0, video_url="x",
                       process_state=ProcessState.SUCCESS),
        ],
    )
    from dce_001.entities import TaskStatus
    state.status = TaskStatus.COMPLETED
    out = tmp_path / "index.md"
    write_index(state, out)
    text = out.read_text(encoding="utf-8")
    assert "## 失败明细" not in text
