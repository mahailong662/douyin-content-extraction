"""DCE-001 命令行入口与生产模块装配."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __product_version__, __version__, m03_audio_decoder, m06_markdown_writer
from .config import AppConfig, load_config
from .doctor import build_doctor_report
from .entities import TaskStatus
from .exceptions import DCEError, InputError, ResourceError
from .log_setup import setup_logger
from . import m01_url_parser
from .m02_douyin_fetcher import F2DouyinFetcher
from .m04_transcriber_faster_whisper import FasterWhisperTranscriber
from .m05_orchestrator import Orchestrator
from .m07_progress import ConsoleProgressEmitter
from .m08_monitor_manager import MonitorManager
from .m08_seen_videos import SeenVideos
from .m09_monitor_runner import MonitorRunner
from .m10_summarizer import Summarizer
from .state import StateStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dce-001",
        description="提取抖音博主视频音频并生成带时间戳的 Markdown 逐字稿",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__} ({__product_version__})",
    )
    parser.add_argument("--url", help="抖音博主主页 URL 或 sec_uid")
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="检查 Python、模型和 CUDA 环境后退出，不需要 URL 或 Cookie",
    )
    parser.add_argument(
        "--device",
        choices=("cuda", "cpu"),
        help="转写设备；覆盖 config.toml",
    )
    parser.add_argument(
        "--model-path",
        type=Path,
        help="显式指定本地 faster-whisper 模型目录",
    )
    parser.add_argument(
        "--cuda-path",
        type=Path,
        help="显式指定 CUDA 运行库根目录或 bin 目录",
    )
    parser.add_argument(
        "--model-size",
        choices=("tiny", "base", "small", "medium", "large-v3", "turbo"),
        help="覆盖 config.toml 中的 Whisper 模型规格",
    )
    parser.add_argument(
        "--compute-type",
        choices=("float16", "int8", "int8_float16", "float32"),
        help="覆盖模型计算精度",
    )
    parser.add_argument(
        "--beam-size",
        type=int,
        help="Whisper 搜索宽度；1 最快，默认读取配置",
    )
    parser.add_argument(
        "--no-cpu-fallback",
        action="store_true",
        help="GPU 模型加载失败时立即停止，不回退到慢速 CPU",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="覆盖 Markdown 输出目录",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        help="仅处理前 N 条；默认不限制，验证运行建议 5～10",
    )
    resume_group = parser.add_mutually_exclusive_group()
    resume_group.add_argument(
        "--task-id",
        help="恢复已有任务时使用的 task_id",
    )
    resume_group.add_argument(
        "--resume-latest",
        action="store_true",
        help="自动恢复该博主最近一个未完成任务",
    )
    parser.add_argument(
        "--list-tasks",
        action="store_true",
        help="列出本地任务状态后退出，不需要 Cookie",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.toml"),
        help="配置文件路径，默认 ./config.toml",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="Cookie 环境文件路径，默认 ./.env",
    )

    # --- 监控命令 ---
    monitor_group = parser.add_argument_group("监控管理")
    monitor_group.add_argument(
        "--add-monitor",
        metavar="URL",
        help="添加博主到监控名单",
    )
    monitor_group.add_argument(
        "--remove-monitor",
        metavar="URL",
        help="从监控名单移除博主",
    )
    monitor_group.add_argument(
        "--list-monitors",
        action="store_true",
        help="列出监控名单中的所有博主",
    )
    monitor_group.add_argument(
        "--monitor",
        action="store_true",
        help="运行一轮监控扫描（检查所有监控博主是否有新视频）",
    )
    monitor_group.add_argument(
        "--monitor-tag",
        metavar="TAG",
        help="仅扫描指定标签（预留）",
    )
    return parser


def build_orchestrator(config: AppConfig) -> Orchestrator:
    """按已批准组件规范装配 M02～M07 的生产实现."""
    logger = setup_logger(
        level=config.log.level,
        log_file=config.log.file_dir / "dce-001.log",
    )
    return Orchestrator(
        config=config,
        fetcher=F2DouyinFetcher(
            max_items=config.fetch.max_items,
            request_timeout=config.fetch.timeout_seconds,
            max_retries=config.fetch.max_retries,
        ),
        decoder=m03_audio_decoder,
        transcriber=FasterWhisperTranscriber(
            device=config.model.device,
            compute_type=(
                "int8"
                if config.model.device == "cpu"
                and config.model.compute_type in ("float16", "int8_float16")
                else config.model.compute_type
            ),
            model_path=config.model.path,
            vad_filter=config.model.vad_filter,
            beam_size=config.model.beam_size,
            allow_cpu_fallback=config.model.allow_cpu_fallback,
        ),
        writer=m06_markdown_writer,
        emitter=ConsoleProgressEmitter(logger),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config, args.env_file)
        state_store = StateStore(config.state.dir)

        # ---- 监控命令 (不需要 --url) ----
        if args.add_monitor:
            return _add_monitor(config, args.add_monitor)
        if args.remove_monitor:
            return _remove_monitor(config, args.remove_monitor)
        if args.list_monitors:
            return _list_monitors(config)
        if args.monitor:
            return _run_monitor(config)

        if args.device:
            config.model.device = args.device
        if args.model_path:
            config.model.path = args.model_path
        if args.cuda_path:
            config.model.cuda_path = args.cuda_path
        if args.doctor:
            ok, report = build_doctor_report(
                device=config.model.device,
                model_path=config.model.path,
                cuda_path=config.model.cuda_path,
            )
            print(report)
            return 0 if ok else 2
        if args.list_tasks:
            _print_tasks(state_store)
            return 0
        if not args.url:
            raise InputError("url_missing", detail="请使用 --url <主页链接>")
        if args.model_size:
            config.model.size = args.model_size
        if args.compute_type:
            config.model.compute_type = args.compute_type
        if args.beam_size is not None:
            config.model.beam_size = args.beam_size
        if args.no_cpu_fallback:
            config.model.allow_cpu_fallback = False
        if (
            config.model.device == "cpu"
            and config.model.compute_type in ("float16", "int8_float16")
        ):
            config.model.compute_type = "int8"
        if args.output_dir:
            config.output.base_dir = args.output_dir
        if args.max_items is not None:
            config.fetch.max_items = args.max_items
        config.validate()
        if config.model.device == "cuda":
            cuda_ok, report = build_doctor_report(
                device="cuda",
                model_path=config.model.path,
                cuda_path=config.model.cuda_path,
            )
            if not cuda_ok:
                if config.model.allow_cpu_fallback:
                    print(
                        "CUDA 环境不可用，已在任务开始前切换到 CPU int8。"
                        "运行 dce-001 --doctor 查看详情。",
                        file=sys.stderr,
                    )
                    config.model.device = "cpu"
                    config.model.compute_type = "int8"
                else:
                    raise ResourceError("cuda_preflight_failed", detail=report)

        run_url = args.url
        task_id = args.task_id
        if args.resume_latest:
            sec_uid = m01_url_parser.parse(args.url)
            latest = state_store.latest_for(sec_uid, resumable_only=True)
            if latest is None:
                raise InputError("no_resumable_task")
            task_id = latest.task_id
            run_url = sec_uid
            print(f"恢复最近任务: {task_id}")

        orchestrator = build_orchestrator(config)
        orchestrator.install_signal_handlers()
        result = orchestrator.run(run_url, task_id=task_id)
    except DCEError as exc:
        # 只输出经过分类的 reason，不回显可能含秘密的 detail。
        print(f"{exc.code}: {exc.reason}", file=sys.stderr)
        return 2

    print(
        f"结果: {result.status.value}; "
        f"总数={result.total}, 成功={result.success}, 失败={result.failed}"
    )
    if result.status == TaskStatus.COMPLETED:
        return 0
    if result.status == TaskStatus.PARTIAL:
        return 1
    return 2


def _print_tasks(store: StateStore) -> None:
    task_ids = store.list_tasks()
    if not task_ids:
        print("暂无本地任务。")
        return
    print("TASK_ID                         STATUS      ITEMS")
    for task_id in task_ids:
        try:
            state = store.load(task_id)
        except Exception:
            print(f"{task_id:<31} CORRUPT     -")
            continue
        print(f"{task_id:<31} {state.status.value:<11} {len(state.items)}")


# ---- 监控命令 helpers ----

def _add_monitor(config: AppConfig, url: str) -> int:
    mgr = MonitorManager(config.monitor.monitor_file)
    try:
        creator = mgr.add(url)
        print(f"已添加监控: {creator.sec_uid}")
        return 0
    except InputError as e:
        print(f"错误: {e.reason}", file=sys.stderr)
        return 2


def _remove_monitor(config: AppConfig, url: str) -> int:
    mgr = MonitorManager(config.monitor.monitor_file)
    try:
        creator = mgr.remove(url)
        print(f"已取消监控: {creator.sec_uid}")
        return 0
    except InputError as e:
        print(f"错误: {e.reason}", file=sys.stderr)
        return 2


def _list_monitors(config: AppConfig) -> int:
    mgr = MonitorManager(config.monitor.monitor_file)
    creators = mgr.list_all()
    if not creators:
        print("监控列表为空。使用 --add-monitor <url> 添加博主。")
        return 0
    print(f"监控列表 ({len(creators)} 位博主):")
    print("-" * 80)
    for c in creators:
        last = c.last_checked_at.strftime("%Y-%m-%d %H:%M") if c.last_checked_at else "从未"
        name = c.display_name or "—"
        print(f"  sec_uid: {c.sec_uid}")
        print(f"  名称: {name}  |  最后检查: {last}")
        print(f"  URL: {c.url}")
        print()
    return 0


def _run_monitor(config: AppConfig) -> int:
    # 环境检查
    if config.model.device == "cuda":
        cuda_ok, report = build_doctor_report(
            device="cuda",
            model_path=config.model.path,
            cuda_path=config.model.cuda_path,
        )
        if not cuda_ok and not config.model.allow_cpu_fallback:
            raise ResourceError("cuda_preflight_failed", detail=report)

    mgr = MonitorManager(config.monitor.monitor_file)
    seen = SeenVideos(config.monitor.seen_file)
    summarizer = Summarizer(
        api_key=config.deepseek.api_key,
        model=config.deepseek.model,
        max_tokens=config.deepseek.max_tokens,
        temperature=config.deepseek.temperature,
    )

    runner = MonitorRunner(config, mgr, seen, summarizer)
    result = runner.run()

    print(f"\n监控扫描完成:")
    print(f"  检查博主: {result.checked}")
    print(f"  新视频: {result.new_videos}")
    print(f"  处理成功: {result.processed}")
    print(f"  失败: {result.failed}")
    if result.errors:
        print(f"  错误:")
        for err in result.errors:
            print(f"    - {err}")

    return 0 if not result.errors or result.processed > 0 else 2


__all__ = ["build_parser", "build_orchestrator", "main", "_run_monitor"]
