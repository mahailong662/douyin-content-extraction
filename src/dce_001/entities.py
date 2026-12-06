"""实体类 (DCE-001).

6 个核心 entity: Creator, MediaItem, Segment, TaskState, FailureRecord, TaskResult.
详见 product spec §10.4 (ENT-01..06) 和 component spec 各模块.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional


# ============================================================
# Enums
# ============================================================

class ProcessState(str, enum.Enum):
    """MediaItem 处理状态机 (architecture spec §12.1)."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class TaskStatus(str, enum.Enum):
    """Task 状态机."""

    INIT = "INIT"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"  # 全部 item 终态但 0 SUCCESS
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class FailureStage(str, enum.Enum):
    """失败发生的阶段 (用于 FailureRecord)."""

    LIST = "list"           # M02 拉列表
    META = "meta"           # M02 拿元信息
    AUDIO = "audio_decode"  # M03 抽音
    TRANSCRIBE = "transcribe"  # M04 转写
    WRITE = "write"         # M06 写 MD


# ============================================================
# Data classes
# ============================================================

@dataclass
class Segment:
    """转写段落 (M04 输出). start/end 单位: 秒."""

    start: float
    end: float
    text: str


@dataclass
class Creator:
    """抖音博主 (ENT-01). 当前 Lite 仅记录 sec_uid."""

    sec_uid: str
    display_name: Optional[str] = None  # 暂不用, 留作扩展


@dataclass
class MediaItem:
    """一条视频 (ENT-02). 4 字段元信息 + 视频源 URL + 处理状态."""

    media_id: str
    title: str
    publish_date: datetime
    like_count: int
    comment_count: int
    video_url: str  # 视频源 URL (供 M03 下载)
    process_state: ProcessState = ProcessState.PENDING
    error_class: Optional[str] = None  # 失败时记录 (e.g. "DATA_ERROR")
    error_stage: Optional[FailureStage] = None
    error_msg: Optional[str] = None
    md_path: Optional[Path] = None  # 成功后记录


@dataclass
class TaskState:
    """任务级状态 (M05 权威, 持久化到 state/{task_id}.json).

    schema_version 锁 1; 升级时写迁移工具.
    """

    schema_version: int = 1
    task_id: str = ""
    sec_uid: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    status: TaskStatus = TaskStatus.INIT
    items: List[MediaItem] = field(default_factory=list)
    config_snapshot: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """序列化为可 JSON 化的 dict."""
        return {
            "schema_version": self.schema_version,
            "task_id": self.task_id,
            "sec_uid": self.sec_uid,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "status": self.status.value,
            "items": [_item_to_dict(i) for i in self.items],
            "config_snapshot": self.config_snapshot,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "TaskState":
        """从 dict 还原 (schema_version 必须匹配)."""
        if d.get("schema_version") != 1:
            raise ValueError(f"unsupported schema_version: {d.get('schema_version')}")
        return cls(
            schema_version=1,
            task_id=d.get("task_id", ""),
            sec_uid=d.get("sec_uid", ""),
            created_at=datetime.fromisoformat(d["created_at"]) if d.get("created_at") else datetime.now(),
            started_at=datetime.fromisoformat(d["started_at"]) if d.get("started_at") else None,
            finished_at=datetime.fromisoformat(d["finished_at"]) if d.get("finished_at") else None,
            status=TaskStatus(d.get("status", "INIT")),
            items=[_item_from_dict(i) for i in d.get("items", [])],
            config_snapshot=d.get("config_snapshot", {}),
        )


def _item_to_dict(item: MediaItem) -> dict:
    return {
        "media_id": item.media_id,
        "title": item.title,
        "publish_date": item.publish_date.isoformat(),
        "like_count": item.like_count,
        "comment_count": item.comment_count,
        "video_url": item.video_url,
        "process_state": item.process_state.value,
        "error_class": item.error_class,
        "error_stage": item.error_stage.value if item.error_stage else None,
        "error_msg": item.error_msg,
        "md_path": str(item.md_path) if item.md_path else None,
    }


def _item_from_dict(d: dict) -> MediaItem:
    return MediaItem(
        media_id=d["media_id"],
        title=d.get("title", ""),
        publish_date=datetime.fromisoformat(d["publish_date"]) if d.get("publish_date") else datetime.fromtimestamp(0),
        like_count=d.get("like_count", 0),
        comment_count=d.get("comment_count", 0),
        video_url=d.get("video_url", ""),
        process_state=ProcessState(d.get("process_state", "PENDING")),
        error_class=d.get("error_class"),
        error_stage=FailureStage(d["error_stage"]) if d.get("error_stage") else None,
        error_msg=d.get("error_msg"),
        md_path=Path(d["md_path"]) if d.get("md_path") else None,
    )


@dataclass
class FailureRecord:
    """失败记录 (ENT-06). 写入 task_index.md 表格."""

    media_id: str
    stage: FailureStage
    error_class: str
    error_msg: str
    retry_count: int = 0


@dataclass
class TaskResult:
    """Orchestrator.run() 的返回值."""

    task_id: str
    status: TaskStatus
    total: int = 0
    success: int = 0
    failed: int = 0
    skipped: int = 0
    failure_reason: Optional[str] = None  # 任务级失败 (如 AuthError) 时填

    @property
    def success_rate(self) -> float:
        return self.success / self.total if self.total else 0.0


@dataclass
class MonitoredCreator:
    """监控名单中的博主 (M08)."""

    url: str
    sec_uid: str
    display_name: str = ""
    added_at: datetime = field(default_factory=datetime.now)
    last_checked_at: Optional[datetime] = None
    last_video_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "sec_uid": self.sec_uid,
            "display_name": self.display_name,
            "added_at": self.added_at.isoformat(),
            "last_checked_at": self.last_checked_at.isoformat() if self.last_checked_at else None,
            "last_video_id": self.last_video_id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MonitoredCreator":
        return cls(
            url=d["url"],
            sec_uid=d["sec_uid"],
            display_name=d.get("display_name", ""),
            added_at=datetime.fromisoformat(d["added_at"]) if d.get("added_at") else datetime.now(),
            last_checked_at=datetime.fromisoformat(d["last_checked_at"]) if d.get("last_checked_at") else None,
            last_video_id=d.get("last_video_id"),
        )


@dataclass
class MonitorResult:
    """--monitor 命令的返回值."""

    checked: int = 0
    new_videos: int = 0
    processed: int = 0
    failed: int = 0
    errors: List[str] = field(default_factory=list)


__all__ = [
    "ProcessState",
    "TaskStatus",
    "FailureStage",
    "Segment",
    "Creator",
    "MediaItem",
    "TaskState",
    "FailureRecord",
    "TaskResult",
    "MonitoredCreator",
    "MonitorResult",
]
