from types import SimpleNamespace

import pytest

from dce_001 import cli
from dce_001.config import AppConfig
from dce_001.entities import TaskStatus
from dce_001.m02_douyin_fetcher import F2DouyinFetcher
from dce_001.m04_transcriber_faster_whisper import FasterWhisperTranscriber


def test_main_requires_url(monkeypatch, tmp_path):
    config = AppConfig()
    config.state.dir = tmp_path / "state"
    monkeypatch.setattr(cli, "load_config", lambda *_args: config)
    assert cli.main([]) == 2


def test_parser_accepts_documented_options(tmp_path):
    args = cli.build_parser().parse_args(
        [
            "--url",
            "SEC_UID",
            "--model-size",
            "tiny",
            "--device",
            "cpu",
            "--output-dir",
            str(tmp_path),
            "--max-items",
            "5",
            "--compute-type",
            "int8_float16",
            "--beam-size",
            "1",
            "--no-cpu-fallback",
        ]
    )
    assert args.url == "SEC_UID"
    assert args.model_size == "tiny"
    assert args.device == "cpu"
    assert args.output_dir == tmp_path
    assert args.max_items == 5
    assert args.compute_type == "int8_float16"
    assert args.beam_size == 1
    assert args.no_cpu_fallback is True


def test_parser_reports_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(["--version"])
    assert exc.value.code == 0
    assert "0.5.0 (DCE-001-A05)" in capsys.readouterr().out


def test_production_assembly_uses_real_m02_and_m04(tmp_path):
    config = AppConfig(douyin_cookie="test-only")
    config.log.file_dir = tmp_path / "logs"
    orchestrator = cli.build_orchestrator(config)
    assert isinstance(orchestrator.fetcher, F2DouyinFetcher)
    assert isinstance(orchestrator.transcriber, FasterWhisperTranscriber)
    assert orchestrator.fetcher.request_timeout == config.fetch.timeout_seconds
    assert orchestrator.fetcher.max_retries == config.fetch.max_retries
    assert orchestrator.transcriber.beam_size == config.model.beam_size
    assert (
        orchestrator.transcriber.allow_cpu_fallback
        == config.model.allow_cpu_fallback
    )


def test_main_applies_overrides_and_returns_success(monkeypatch, tmp_path):
    config = AppConfig(douyin_cookie="test-only")
    captured = {}

    class FakeOrchestrator:
        def install_signal_handlers(self):
            captured["signal"] = True

        def run(self, url, task_id=None):
            captured["url"] = url
            captured["task_id"] = task_id
            return SimpleNamespace(
                status=TaskStatus.COMPLETED,
                total=1,
                success=1,
                failed=0,
            )

    monkeypatch.setattr(cli, "load_config", lambda *_args: config)
    monkeypatch.setattr(
        cli,
        "build_orchestrator",
        lambda cfg: captured.setdefault("config", cfg) and FakeOrchestrator(),
    )

    code = cli.main(
        [
            "--url",
            "SEC_UID",
            "--model-size",
            "tiny",
            "--device",
            "cpu",
            "--output-dir",
            str(tmp_path),
            "--task-id",
            "resume-1",
            "--max-items",
            "5",
            "--compute-type",
            "int8_float16",
            "--beam-size",
            "1",
            "--no-cpu-fallback",
        ]
    )
    assert code == 0
    assert config.model.size == "tiny"
    assert config.model.device == "cpu"
    assert config.model.compute_type == "int8"
    assert config.output.base_dir == tmp_path
    assert config.fetch.max_items == 5
    assert config.model.beam_size == 1
    assert config.model.allow_cpu_fallback is False
    assert captured["url"] == "SEC_UID"
    assert captured["task_id"] == "resume-1"


def test_main_does_not_echo_secret_on_config_error(monkeypatch, capsys):
    secret = "VERY_SECRET_COOKIE"
    config = AppConfig(douyin_cookie="")
    monkeypatch.setattr(cli, "load_config", lambda *_args: config)

    code = cli.main(["--url", f"SEC_UID_{secret}"])
    output = capsys.readouterr()
    assert code == 2
    assert secret not in output.err


def test_list_tasks_does_not_require_cookie(monkeypatch, tmp_path, capsys):
    config = AppConfig()
    config.state.dir = tmp_path / "state"
    monkeypatch.setattr(cli, "load_config", lambda *_args: config)
    assert cli.main(["--list-tasks"]) == 0
    assert "暂无本地任务" in capsys.readouterr().out


def test_resume_latest_uses_matching_task(monkeypatch, tmp_path):
    from dce_001.entities import TaskState
    from dce_001.state import StateStore

    config = AppConfig(douyin_cookie="test-only")
    config.state.dir = tmp_path / "state"
    store = StateStore(config.state.dir)
    store.save(
        TaskState(
            task_id="resume-me",
            sec_uid="MS4wLjABAAAA_resume",
            status=TaskStatus.RUNNING,
        )
    )
    captured = {}

    class FakeOrchestrator:
        def install_signal_handlers(self):
            pass

        def run(self, url, task_id=None):
            captured.update(url=url, task_id=task_id)
            return SimpleNamespace(
                status=TaskStatus.COMPLETED,
                total=0,
                success=0,
                failed=0,
            )

    monkeypatch.setattr(cli, "load_config", lambda *_args: config)
    monkeypatch.setattr(cli, "build_orchestrator", lambda _cfg: FakeOrchestrator())
    code = cli.main(
        ["--url", "MS4wLjABAAAA_resume", "--resume-latest"]
    )
    assert code == 0
    assert captured == {
        "url": "MS4wLjABAAAA_resume",
        "task_id": "resume-me",
    }
