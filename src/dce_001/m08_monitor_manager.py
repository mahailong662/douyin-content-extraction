"""M08 - 监控名单管理.

管理被监控博主的增删查，持久化到 JSON 文件.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from . import m01_url_parser
from .entities import MonitoredCreator
from .exceptions import InputError


class MonitorManager:
    """监控名单 CRUD.

    持久化格式: state/monitors.json
    """

    def __init__(self, file_path: Path) -> None:
        self._path = file_path
        self._creators: List[MonitoredCreator] = []
        self._by_sec_uid: dict[str, MonitoredCreator] = {}
        self._load()

    # ----- CRUD -----

    def add(self, url: str) -> MonitoredCreator:
        """添加博主到监控名单.

        Raises:
            InputError: sec_uid 解析失败或已存在
        """
        sec_uid = m01_url_parser.parse(url)
        if sec_uid in self._by_sec_uid:
            raise InputError(
                "monitor_duplicate",
                detail=f"博主 {sec_uid} 已在监控列表中",
            )
        creator = MonitoredCreator(url=url, sec_uid=sec_uid)
        self._creators.append(creator)
        self._by_sec_uid[sec_uid] = creator
        self._save()
        return creator

    def remove(self, url: str) -> MonitoredCreator:
        """从监控名单移除博主.

        Raises:
            InputError: 未找到
        """
        sec_uid = m01_url_parser.parse(url)
        if sec_uid not in self._by_sec_uid:
            raise InputError(
                "monitor_not_found",
                detail=f"博主 {sec_uid} 不在监控列表中",
            )
        creator = self._by_sec_uid.pop(sec_uid)
        self._creators = [c for c in self._creators if c.sec_uid != sec_uid]
        self._save()
        return creator

    def list_all(self) -> List[MonitoredCreator]:
        """返回所有被监控博主（按添加时间排序）."""
        return list(self._creators)

    def get(self, sec_uid: str) -> Optional[MonitoredCreator]:
        """按 sec_uid 查找."""
        return self._by_sec_uid.get(sec_uid)

    def touch(self, sec_uid: str) -> None:
        """更新最后检查时间."""
        creator = self._by_sec_uid.get(sec_uid)
        if creator is not None:
            creator.last_checked_at = datetime.now()
            self._save()

    def update_last_video(self, sec_uid: str, video_id: str) -> None:
        """记录已处理的最新视频 ID."""
        creator = self._by_sec_uid.get(sec_uid)
        if creator is not None:
            creator.last_video_id = video_id

    # ----- 持久化 -----

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        raw_list: list = data.get("creators", [])
        for raw in raw_list:
            try:
                creator = MonitoredCreator.from_dict(raw)
                self._creators.append(creator)
                self._by_sec_uid[creator.sec_uid] = creator
            except (KeyError, TypeError, ValueError):
                continue

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": 1,
            "updated_at": datetime.now().isoformat(),
            "creators": [c.to_dict() for c in self._creators],
        }
        self._path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


__all__ = ["MonitorManager"]
