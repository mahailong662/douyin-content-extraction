"""M09 - 监控运行器.

遍历监控名单, 对**上次检查之后发布的**新视频运行 DCE-001 处理管道 + AI 总结.

"新"的判定基于已处理记录（``state/seen_videos.json``），不基于发布日期窗口——
博主几点发都可能，按日期窗口过滤会漏掉当天早于运行时间的全部内容。
"""

from __future__ import annotations

import logging
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from . import m01_url_parser, m03_audio_decoder, m06_markdown_writer
from .config import AppConfig
from .entities import MediaItem, MonitoredCreator, MonitorResult, ProcessState
from .exceptions import AuthError, Cancelled, DataError, ExternalError
from .m02_douyin_fetcher import F2DouyinFetcher
from .m04_transcriber_faster_whisper import FasterWhisperTranscriber
from .m08_monitor_manager import MonitorManager
from .m08_seen_videos import SeenVideos
from .m10_summarizer import Summarizer

NOW = datetime.now  # 可被测试替换


class MonitorRunner:
    """监控运行器.

    用法:
        runner = MonitorRunner(config, manager, seen, summarizer)
        result = runner.run()
    """

    def __init__(
        self,
        config: AppConfig,
        manager: MonitorManager,
        seen: SeenVideos,
        summarizer: Summarizer,
    ) -> None:
        self._config = config
        self._manager = manager
        self._seen = seen
        self._summarizer = summarizer
        self._logger = logging.getLogger("dce_001.m09")

    def run(self, sec_uid_filter: Optional[str] = None) -> MonitorResult:
        """执行一轮监控扫描.

        Args:
            sec_uid_filter: 可选，只检查指定博主
        """
        result = MonitorResult()
        creators = self._manager.list_all()

        if sec_uid_filter:
            creators = [c for c in creators if c.sec_uid == sec_uid_filter]
            if not creators:
                result.errors.append(f"博主 {sec_uid_filter} 不在监控列表中")
                return result

        if not creators:
            self._logger.info("监控列表为空, 跳过")
            return result

        result.checked = len(creators)

        # 复用 SHV-001 fetcher（不限制数量，取首页 ~20 条即可覆盖上次检查以来的新视频）
        fetcher = F2DouyinFetcher(
            max_items=20,
            request_timeout=self._config.fetch.timeout_seconds,
            max_retries=self._config.fetch.max_retries,
        )

        for creator in creators:
            try:
                count = self._check_creator(fetcher, creator)
                result.new_videos += count
                result.processed += count
            except AuthError as e:
                self._logger.error(
                    f"监控 {creator.sec_uid}: Cookie 失效, 终止扫描"
                )
                result.errors.append(f"Cookie 失效: {e.reason}")
                break  # Cookie 失效则不再继续
            except ExternalError as e:
                self._logger.warning(
                    f"监控 {creator.sec_uid}: 网络错误 {e.reason}"
                )
                result.errors.append(f"{creator.sec_uid}: {e.reason}")
            except Exception as e:
                self._logger.exception(
                    f"监控 {creator.sec_uid}: 未预期错误"
                )
                result.errors.append(f"{creator.sec_uid}: {type(e).__name__}")

        return result

    def _check_creator(
        self,
        fetcher: F2DouyinFetcher,
        creator: MonitoredCreator,
    ) -> int:
        """检查单个博主的更新.

        Returns: 本次处理的新视频数量
        """
        self._logger.info(
            f"检查博主: {creator.sec_uid} ({creator.display_name or '未命名'})"
        )

        # 获取视频列表
        items = fetcher.get_list(creator.sec_uid, self._config.douyin_cookie)

        cfg = self._config.monitor
        # 只认"最近 lookback_days 天内发布"的视频：够容忍漏跑一两天，
        # 又不会因为"没处理过"就把几个月前的历史视频拖下来转写。
        cutoff = NOW() - timedelta(days=cfg.lookback_days)
        unseen = [
            item for item in items
            if self._seen.is_new(creator.sec_uid, item.media_id)
        ]
        recent = [item for item in unseen if item.publish_date >= cutoff]
        # 抓取器返回的顺序不保证从新到旧（实测为旧→新），必须先排序再切片，
        # 否则"首次只取最新 N 条"会取到最旧的一条。
        recent.sort(key=lambda i: i.publish_date, reverse=True)

        # 首次监控该博主：订阅从此刻开始。
        # 回看窗口之外的旧视频、以及超出 first_run_limit 的部分，
        # 只登记为"已见"（不下载、不转写），避免首次就把历史全部转写。
        if not self._seen.has_history(creator.sec_uid):
            keep = recent[: cfg.first_run_limit] if cfg.first_run_limit > 0 else []
            backlog = [item for item in unseen if item not in keep]
            self._seen.mark_many(
                creator.sec_uid, [item.media_id for item in backlog]
            )
            if backlog:
                self._logger.info(
                    f"  {creator.sec_uid}: 首次监控，登记 {len(backlog)} 条历史视频，"
                    f"仅处理最新 {len(keep)} 条"
                )
            recent = keep

        new_items = recent

        self._manager.touch(creator.sec_uid)

        if not new_items:
            self._logger.info(f"  {creator.sec_uid}: 无新视频")
            return 0

        self._logger.info(f"  {creator.sec_uid}: 发现 {len(new_items)} 条新视频")

        # 处理每条新视频
        transcriber = FasterWhisperTranscriber(
            device=self._config.model.device,
            compute_type=self._config.model.compute_type,
            model_path=self._config.model.path,
            vad_filter=self._config.model.vad_filter,
            beam_size=self._config.model.beam_size,
            allow_cpu_fallback=self._config.model.allow_cpu_fallback,
        )

        processed = 0
        for item in new_items:
            try:
                self._process_item(item, creator, transcriber)
                self._seen.mark_seen(creator.sec_uid, item.media_id)
                if creator.last_video_id is None or item.media_id > (
                    creator.last_video_id or ""
                ):
                    self._manager.update_last_video(creator.sec_uid, item.media_id)
                processed += 1
            except (DataError, ExternalError) as e:
                self._logger.warning(
                    f"  {creator.sec_uid}/{item.media_id}: 处理失败 ({e.reason})"
                )
            except Exception:
                self._logger.exception(
                    f"  {creator.sec_uid}/{item.media_id}: 未预期错误, 跳过"
                )

        return processed

    def _process_item(
        self,
        item: MediaItem,
        creator: MonitoredCreator,
        transcriber: FasterWhisperTranscriber,
    ) -> None:
        """处理单条视频: 下载 → 转写 → 写 MD → AI 总结."""
        self._logger.info(f"  处理: {item.title[:40]} ({item.media_id})")

        with tempfile.TemporaryDirectory() as td:
            wav_path = Path(td) / f"{item.media_id}.wav"

            # M03: 下载音频
            t0 = time.perf_counter()
            m03_audio_decoder.download(item.video_url, wav_path)
            self._logger.info(
                f"    M03 下载完成 ({time.perf_counter() - t0:.1f}s)"
            )

            # M04: 转写
            t0 = time.perf_counter()
            segments = transcriber.transcribe(
                wav_path, model_size=self._config.model.size
            )
            self._logger.info(
                f"    M04 转写完成 ({time.perf_counter() - t0:.1f}s)"
            )

            # M06: 写 MD
            out_dir = self._config.output.base_dir / creator.sec_uid
            md_path = out_dir / f"{item.media_id}.md"
            md_path = m06_markdown_writer.write(item, segments, md_path)
            item.md_path = md_path
            item.process_state = ProcessState.SUCCESS

            # M10: AI 总结
            transcript = m06_markdown_writer._merge_segments(segments)
            summary = self._summarizer.summarize(transcript, item.title)

            if summary:
                self._append_summary(md_path, summary)
                self._logger.info(f"    M10 AI 总结完成")

    @staticmethod
    def _append_summary(md_path: Path, summary: str) -> None:
        """在已生成的 MD 文件末尾追加 AI 摘要段."""
        text = md_path.read_text(encoding="utf-8")
        summary_block = (
            "\n\n---\n\n"
            "## AI 内容摘要\n\n"
            f"{summary}\n"
        )
        if "## AI 内容摘要" in text:
            # 已存在摘要，替换
            idx = text.index("## AI 内容摘要")
            text = text[:idx].rstrip() + summary_block
        else:
            text = text.rstrip() + summary_block
        md_path.write_text(text, encoding="utf-8")


__all__ = ["MonitorRunner"]
