"""M06 - Markdown 生成.

write(meta, segments, out_path) -> 写一条视频的 .md
write_index(state, out_path) -> 写任务级索引

UTF-8 无 BOM，含 frontmatter、元信息表和连续语音正文。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import List, Union

from .entities import MediaItem, ProcessState, Segment, TaskState


# 时间戳格式化
def _fmt_ts(seconds: float) -> str:
    """秒数 -> HH:MM:SS."""
    s = int(seconds)
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:02d}"


def _escape_yaml_string(s: str) -> str:
    """YAML 字符串转义: 包裹双引号, 转义反斜杠/引号."""
    if not s:
        return '""'
    # 如果含特殊字符, 用双引号包裹
    if any(c in s for c in [":", "#", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`", "\n", "\\"]):
        escaped = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
        return f'"{escaped}"'
    return s


# 标题中可能影响 Markdown 的字符 (例如 #) 简单清洗
_TITLE_BAD = re.compile(r"[#`*_~\[\]<>|]")
_SENTENCE_END = set("。！？!?；;：:，,、…")


def _clean_title_for_h1(title: str) -> str:
    return _TITLE_BAD.sub("", title).strip() or "(无标题)"


def _merge_segments(segments: List[Segment]) -> str:
    """把模型时间片合并成一个可阅读的连续中文段落。"""
    parts = [segment.text.strip() for segment in segments if segment.text.strip()]
    if not parts:
        return ""
    merged = []
    for index, part in enumerate(parts):
        is_last = index == len(parts) - 1
        if part[-1] not in _SENTENCE_END:
            part += "。" if is_last else "，"
        merged.append(part)
    return "".join(merged)


def write(
    meta: MediaItem,
    segments: List[Segment],
    out_path: Union[str, Path],
) -> Path:
    """写一条视频的 .md.

    文件结构:
        ---
        title: ...
        date: ...
        likes: ...
        comments: ...
        media_id: ...
        ---
        # <title>
        | 字段 | 值 |
        ...
        ## 语音转文字
        <连续正文>
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "---",
        f"title: {_escape_yaml_string(meta.title)}",
        f"date: {meta.publish_date.isoformat()}",
        f"likes: {meta.like_count}",
        f"comments: {meta.comment_count}",
        f"media_id: {meta.media_id}",
        "---",
        "",
        f"# {_clean_title_for_h1(meta.title)}",
        "",
        "| 字段 | 值 |",
        "|---|---|",
        f"| 标题 | {meta.title} |",
        f"| 发布日期 | {meta.publish_date.date()} |",
        f"| 点赞 | {meta.like_count} |",
        f"| 评论 | {meta.comment_count} |",
        "",
        "## 语音转文字",
        "",
    ]
    transcript = _merge_segments(segments)
    lines.append(transcript or "（未识别到有效语音内容）")
    lines.append("")

    content = "\n".join(lines)
    # UTF-8 无 BOM
    with out_path.open("w", encoding="utf-8", newline="") as f:
        f.write(content)

    return out_path


def write_index(state: TaskState, out_path: Union[str, Path]) -> Path:
    """写任务级索引 .md (汇总本次所有 video 状态)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    total = len(state.items)
    success = sum(1 for i in state.items if i.process_state == ProcessState.SUCCESS)
    failed = sum(1 for i in state.items if i.process_state == ProcessState.FAILED)
    skipped = sum(1 for i in state.items if i.process_state == ProcessState.SKIPPED)

    lines = [
        "---",
        f"task_id: {state.task_id}",
        f"sec_uid: {state.sec_uid}",
        f"status: {state.status.value}",
        f"created_at: {state.created_at.isoformat()}",
        "---",
        "",
        f"# 任务索引 {state.task_id[:16]}",
        "",
        f"- 任务状态: **{state.status.value}**",
        f"- 视频总数: **{total}** (成功 {success} / 失败 {failed} / 跳过 {skipped})",
        "",
        "## 视频列表",
        "",
        "| # | 标题 | 发布日期 | 点赞 | 评论 | 状态 | .md |",
        "|---|---|---|---|---|---|---|",
    ]

    for idx, item in enumerate(state.items, 1):
        status = item.process_state.value
        if item.process_state == ProcessState.FAILED and item.error_msg:
            status = f"FAILED ({item.error_msg[:30]})"
        md_link = f"[link]({item.md_path.name})" if item.md_path else "—"
        # 截断标题
        title = item.title[:40] + "..." if len(item.title) > 40 else item.title
        lines.append(
            f"| {idx} | {title} | {item.publish_date.date()} | "
            f"{item.like_count} | {item.comment_count} | {status} | {md_link} |"
        )

    if failed > 0:
        lines.extend([
            "",
            "## 失败明细",
            "",
        ])
        for item in state.items:
            if item.process_state == ProcessState.FAILED:
                lines.append(
                    f"- **{item.title[:40]}** "
                    f"(`{item.media_id}`) - "
                    f"stage=`{item.error_stage.value if item.error_stage else '?'}` "
                    f"class=`{item.error_class or '?'}` "
                    f"msg=`{item.error_msg or ''}`"
                )

    content = "\n".join(lines)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        f.write(content)

    return out_path


__all__ = ["write", "write_index", "_fmt_ts", "_merge_segments"]
