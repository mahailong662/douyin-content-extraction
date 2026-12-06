"""状态文件读写 (M05 权威).

JSON 格式, schema_version 锁 1.
原子写: write to tmp -> os.replace, 防 crash 中途损坏.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from .entities import TaskState, TaskStatus
from .secret_filter import scrub


SCHEMA_VERSION = 1


def new_task_id() -> str:
    """生成 task_id (UUID hex, 8 chars prefix for CLI 友好)."""
    full = uuid.uuid4().hex
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{full[:8]}"


class StateStore:
    """state/{task_id}.json 的读写封装."""

    def __init__(self, base_dir: Path = Path("./state")) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, task_id: str) -> Path:
        return self.base_dir / f"{task_id}.json"

    def exists(self, task_id: str) -> bool:
        return self.path_for(task_id).exists()

    def load(self, task_id: str) -> TaskState:
        """加载; 不存在抛 FileNotFoundError."""
        path = self.path_for(task_id)
        if not path.exists():
            raise FileNotFoundError(f"task state not found: {task_id}")
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        return TaskState.from_dict(raw)

    def save(self, state: TaskState) -> None:
        """原子保存. 写入 tmp, fsync, os.replace 覆盖.

        secret_filter 在序列化前过滤 dict (defense in depth).
        """
        path = self.path_for(state.task_id)
        data = _scrub_dict(state.to_dict())
        # 原子写: tmp -> rename
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self.base_dir), prefix=f".{state.task_id}.", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except Exception:
            # 清理 tmp
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def list_tasks(self) -> list[str]:
        """列出所有 task_id (按修改时间倒序)."""
        files = list(self.base_dir.glob("*.json"))
        return sorted(
            (f.stem for f in files),
            key=lambda tid: self.path_for(tid).stat().st_mtime,
            reverse=True,
        )

    def latest_for(
        self,
        sec_uid: str,
        *,
        resumable_only: bool = False,
    ) -> Optional[TaskState]:
        """返回指定博主最新任务；可只查找尚可继续的任务."""
        terminal = {TaskStatus.COMPLETED, TaskStatus.CANCELLED}
        for task_id in self.list_tasks():
            try:
                state = self.load(task_id)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if state.sec_uid != sec_uid:
                continue
            if resumable_only and state.status in terminal:
                continue
            return state
        return None


def _scrub_dict(d: dict) -> dict:
    """递归对 dict 的 string value 做 secret scrub."""
    out = {}
    for k, v in d.items():
        if isinstance(v, str):
            out[k] = scrub(v)
        elif isinstance(v, dict):
            out[k] = _scrub_dict(v)
        elif isinstance(v, list):
            out[k] = [_scrub_dict(i) if isinstance(i, dict) else (scrub(i) if isinstance(i, str) else i) for i in v]
        else:
            out[k] = v
    return out


__all__ = ["StateStore", "SCHEMA_VERSION", "new_task_id"]
