import io
import logging

from dce_001.m07_progress import (
    CompositeProgressEmitter,
    ConsoleProgressEmitter,
    EventType,
    LogProgressEmitter,
    ProgressEvent,
)


def _event(detail="完成"):
    return ProgressEvent(
        type=EventType.WARNING,
        task_id="task-1",
        current=1,
        total=2,
        detail=detail,
    )


def test_console_emitter_outputs_event():
    output = io.StringIO()
    logger = logging.getLogger("test_m07_console")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    emitter = ConsoleProgressEmitter(logger, file=output)
    emitter.emit(_event())
    assert "完成" in output.getvalue()


def test_console_emitter_scrubs_secret():
    output = io.StringIO()
    logger = logging.getLogger("test_m07_scrub")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    ConsoleProgressEmitter(logger, file=output).emit(
        _event("cookie=VERY_SECRET_VALUE")
    )
    assert "VERY_SECRET_VALUE" not in output.getvalue()


def test_console_emitter_does_not_crash_on_emoji_in_gbk_stream():
    class GbkStream:
        encoding = "gbk"

        def __init__(self):
            self.parts = []

        def write(self, value):
            value.encode(self.encoding)
            self.parts.append(value)

        def flush(self):
            pass

    output = GbkStream()
    logger = logging.getLogger("test_m07_gbk")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    ConsoleProgressEmitter(logger, file=output).emit(_event("标题🐶"))
    assert "标题?" in "".join(output.parts)


def test_log_emitter_appends_and_scrubs(tmp_path):
    path = tmp_path / "run.log"
    emitter = LogProgressEmitter(path)
    emitter.emit(_event("sessionid=VERY_SECRET_VALUE"))
    content = path.read_text(encoding="utf-8")
    assert "WARNING" in content
    assert "VERY_SECRET_VALUE" not in content


def test_composite_emitter_isolates_failure(tmp_path):
    class Broken:
        def emit(self, _event):
            raise OSError("broken")

        def finish(self):
            raise OSError("broken")

    path = tmp_path / "run.log"
    composite = CompositeProgressEmitter([Broken(), LogProgressEmitter(path)])
    composite.emit(_event())
    composite.finish()
    assert "完成" in path.read_text(encoding="utf-8")
