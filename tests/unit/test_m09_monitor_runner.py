"""M09 监控筛选逻辑的回归测试.

覆盖 2026-10-13 实际发生的 bug：
只按"未处理过"判断新视频，导致首次订阅时把可见的全部历史视频
（最远回溯到 2024 年）当成新视频下载转写——65 条，耗时 23 分钟。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from dce_001 import m09_monitor_runner as m09
from dce_001.config import AppConfig
from dce_001.entities import MediaItem
from dce_001.m08_monitor_manager import MonitorManager
from dce_001.m08_seen_videos import SeenVideos
from dce_001.m10_summarizer import Summarizer

NOW = datetime(2026, 10, 14, 6, 30, 0)


def _item(days_ago: float, media_id: str) -> MediaItem:
    return MediaItem(
        media_id=media_id,
        title=f"video {media_id}",
        publish_date=NOW - timedelta(days=days_ago),
        like_count=0,
        comment_count=0,
        video_url="https://example.invalid/v.mp4",
    )


class FakeFetcher:
    def __init__(self, items):
        self._items = items

    def get_list(self, sec_uid, cookie):  # noqa: ARG002
        return list(self._items)


class NoopTranscriber:
    def __init__(self, **kwargs):  # noqa: ARG002
        pass

    def transcribe(self, path, model_size=None):  # noqa: ARG002
        return []


@pytest.fixture()
def runner(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(m09, "NOW", lambda: NOW)
    monkeypatch.setattr(m09, "FasterWhisperTranscriber", NoopTranscriber)

    config = AppConfig()
    config.douyin_cookie = "cookie"
    config.monitor.lookback_days = 3
    config.monitor.first_run_limit = 1

    manager = MonitorManager(tmp_path / "monitors.json")
    seen = SeenVideos(tmp_path / "seen.json")
    summarizer = Summarizer(api_key="", model="none", max_tokens=1, temperature=0)

    r = m09.MonitorRunner(config, manager, seen, summarizer)
    processed: list[str] = []

    def fake_process(item, creator, transcriber):  # noqa: ARG001
        processed.append(item.media_id)

    monkeypatch.setattr(r, "_process_item", fake_process)
    r.processed_ids = processed  # type: ignore[attr-defined]
    r.seen = seen  # type: ignore[attr-defined]
    return r


def test_first_subscription_does_not_dump_backlog(runner):
    """首次订阅：只处理最新 1 条，其余可见历史全部只登记不处理。"""
    creator = runner._manager.add("MS4wLjABAAAAfirst")
    # 20 条，跨度一年
    items = [_item(i * 18, f"v{i:02d}") for i in range(20)]
    runner._check_creator(FakeFetcher(items), runner._manager.get(creator.sec_uid))

    assert runner.processed_ids == ["v00"]  # 只处理最新一条
    # 其余 19 条已登记，不会在下一轮重新出现
    for i in range(1, 20):
        assert not runner.seen.is_new(creator.sec_uid, f"v{i:02d}")
    assert runner.seen.is_new(creator.sec_uid, "never-seen")


def test_first_subscription_takes_newest_even_if_input_is_oldest_first(runner):
    """回归：抓取器实际返回的是旧→新，首次订阅仍须取到最新一条。

    2026-10-16 实测 bug：歌白说首次订阅取到了 2024-08-05 的视频，
    而它最新的一条是 2026-10-05——因为切片发生在排序之前。
    """
    creator = runner._manager.add("MS4wLjABAAAAorder")
    # 故意按"从旧到新"喂进去（模拟真实抓取器顺序）：
    # 下标 0 = 最旧(342 天前, id=v00)，下标 19 = 最新(今天, id=v19)
    items = [_item((19 - i) * 18, f"v{i:02d}") for i in range(20)]
    runner._check_creator(FakeFetcher(items), runner._manager.get(creator.sec_uid))

    # 必须处理最新的 v19，而不是列表里排在前面的最旧那条
    assert runner.processed_ids == ["v19"]


def test_incremental_only_takes_recent_unseen(runner):
    """常规增量：只处理未见过、且落在回看窗口内的视频。"""
    creator = runner._manager.add("MS4wLjABAAAAsecond")
    runner.seen.mark_many(creator.sec_uid, [f"old{i}" for i in range(5)])

    items = (
        [_item(0.2, "fresh-1"), _item(1.0, "fresh-2"), _item(2.5, "fresh-3")]
        + [_item(10, "stale-1"), _item(400, "stale-2")]      # 窗口外
        + [_item(0.5, f"old{i}") for i in range(5)]          # 已见过
    )
    runner._check_creator(FakeFetcher(items), runner._manager.get(creator.sec_uid))

    assert sorted(runner.processed_ids) == ["fresh-1", "fresh-2", "fresh-3"]
    # 窗口外的旧视频没有被处理，也没有被登记（允许以后人工补）
    assert "stale-1" not in runner.processed_ids


def test_no_new_videos_when_everything_seen(runner):
    creator = runner._manager.add("MS4wLjABAAAAthird")
    items = [_item(i, f"v{i}") for i in range(5)]
    runner.seen.mark_many(creator.sec_uid, [i.media_id for i in items])

    count = runner._check_creator(FakeFetcher(items), runner._manager.get(creator.sec_uid))
    assert count == 0
    assert runner.processed_ids == []


def test_recent_videos_are_processed_newest_first(runner):
    creator = runner._manager.add("MS4wLjABAAAAfourth")
    runner.seen.mark_many(creator.sec_uid, ["seed"])
    items = [_item(3.0, "older"), _item(0.1, "newest"), _item(1.0, "middle")]
    runner._check_creator(FakeFetcher(items), runner._manager.get(creator.sec_uid))
    assert runner.processed_ids == ["newest", "middle", "older"]
