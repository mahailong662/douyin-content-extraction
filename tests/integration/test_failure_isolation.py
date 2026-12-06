from datetime import datetime

from dce_001.config import AppConfig
from dce_001.entities import MediaItem, ProcessState, TaskStatus
from dce_001.m04_transcriber import FakeTranscriber
from dce_001.m05_orchestrator import (
    FakeAudioDecoder,
    FakeDouyinFetcher,
    ListEmitter,
    Orchestrator,
)
from dce_001 import m06_markdown_writer
from dce_001.state import StateStore


def test_one_failure_does_not_block_four_successes(tmp_path):
    items = [
        MediaItem(
            media_id=f"v{i}",
            title=f"视频 {i}",
            publish_date=datetime(2026, 1, i),
            like_count=i,
            comment_count=i,
            video_url=f"https://fake.cdn/v{i}.mp4",
        )
        for i in range(1, 6)
    ]
    config = AppConfig(douyin_cookie="test-only")
    config.output.base_dir = tmp_path / "output"
    config.state.dir = tmp_path / "state"
    orchestrator = Orchestrator(
        config=config,
        fetcher=FakeDouyinFetcher(items=items),
        decoder=FakeAudioDecoder(fail_media_ids={"v1"}),
        transcriber=FakeTranscriber(),
        writer=m06_markdown_writer,
        emitter=ListEmitter(),
        state_store=StateStore(config.state.dir),
    )

    result = orchestrator.run("MS4wLjABAAAA_failure_isolation")
    assert result.status == TaskStatus.PARTIAL
    assert result.success == 4
    assert result.failed == 1
    assert items[0].process_state == ProcessState.FAILED
    assert all(i.process_state == ProcessState.SUCCESS for i in items[1:])

    index = next(config.output.base_dir.rglob("task_index.md"))
    content = index.read_text(encoding="utf-8")
    assert "PARTIAL" in content
    assert "FAILED" in content
    assert content.count("[link]") == 4
