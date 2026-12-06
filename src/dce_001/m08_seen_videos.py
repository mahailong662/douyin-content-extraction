"""M08 - 已处理视频追踪.

记录每个博主已处理过的视频 ID，避免重复处理.
持久化格式: state/seen_videos.json
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Set


class SeenVideos:
    """已处理视频 ID 集合.

    格式:
        {"<sec_uid>": ["video_id_1", "video_id_2", ...]}
    """

    def __init__(self, file_path: Path) -> None:
        self._path = file_path
        self._seen: dict[str, Set[str]] = {}
        self._load()

    def is_new(self, sec_uid: str, video_id: str) -> bool:
        """判断该视频是否未处理过."""
        return video_id not in self._seen.get(sec_uid, set())

    def has_history(self, sec_uid: str) -> bool:
        """该博主是否已有处理记录（用于区分首次监控）."""
        return bool(self._seen.get(sec_uid))

    def mark_seen(self, sec_uid: str, video_id: str) -> None:
        """标记视频为已处理."""
        if sec_uid not in self._seen:
            self._seen[sec_uid] = set()
        self._seen[sec_uid].add(video_id)
        self._save()

    def mark_many(self, sec_uid: str, video_ids: "list[str] | tuple[str, ...]") -> None:
        """批量标记为已见（只登记，不处理）——用于首次订阅时跳过历史视频."""
        if not video_ids:
            return
        if sec_uid not in self._seen:
            self._seen[sec_uid] = set()
        self._seen[sec_uid].update(video_ids)
        self._save()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        seen_ids: dict = data.get("seen_ids", {})
        for sec_uid, ids in seen_ids.items():
            if isinstance(ids, list):
                self._seen[sec_uid] = set(ids)

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        seen_ids = {k: sorted(v) for k, v in self._seen.items()}
        data = {
            "version": 1,
            "updated_at": datetime.now().isoformat(),
            "seen_ids": seen_ids,
        }
        self._path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


__all__ = ["SeenVideos"]
