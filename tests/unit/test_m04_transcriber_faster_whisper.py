from types import SimpleNamespace

import pytest

from dce_001.exceptions import DataError, InternalError, ResourceError
from dce_001.m04_transcriber_faster_whisper import FasterWhisperTranscriber


class FakeModel:
    def __init__(self, segments=None, error=None):
        self.segments = segments or [
            SimpleNamespace(start=0, end=1.5, text=" 第一段 "),
            SimpleNamespace(start=1.5, end=2, text="第二段"),
        ]
        self.error = error
        self.calls = 0

    def transcribe(self, *_args, **_kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return iter(self.segments), SimpleNamespace(language="zh")


def _wav(tmp_path):
    path = tmp_path / "sample.wav"
    path.write_bytes(b"not-empty")
    return path


def test_maps_segments_and_reuses_same_model(tmp_path):
    created = []

    def factory(*_args, **_kwargs):
        model = FakeModel()
        created.append(model)
        return model

    transcriber = FasterWhisperTranscriber(model_factory=factory)
    first = transcriber.transcribe(_wav(tmp_path), model_size="small")
    second = transcriber.transcribe(_wav(tmp_path), model_size="small")

    assert [s.text for s in first] == ["第一段", "第二段"]
    assert len(created) == 1
    assert created[0].calls == 2
    assert second[0].end == 1.5


def test_forces_chinese_and_normalizes_to_simplified(tmp_path):
    model = FakeModel(
        segments=[SimpleNamespace(start=0, end=1, text="一條繁體視頻")]
    )
    transcriber = FasterWhisperTranscriber(
        model_factory=lambda *_args, **_kwargs: model
    )
    result = transcriber.transcribe(_wav(tmp_path))
    assert result[0].text == "一条繁体视频"


def test_different_model_size_loads_separate_model(tmp_path):
    calls = []

    def factory(size, **kwargs):
        calls.append((size, kwargs))
        return FakeModel()

    transcriber = FasterWhisperTranscriber(model_factory=factory)
    transcriber.transcribe(_wav(tmp_path), model_size="tiny")
    transcriber.transcribe(_wav(tmp_path), model_size="small")
    assert [call[0] for call in calls] == ["tiny", "small"]


def test_cuda_load_failure_falls_back_to_cpu_int8(tmp_path):
    calls = []

    def factory(_size, **kwargs):
        calls.append(kwargs)
        if kwargs["device"] == "cuda":
            raise RuntimeError("cuda unavailable")
        return FakeModel()

    transcriber = FasterWhisperTranscriber(model_factory=factory)
    transcriber.transcribe(_wav(tmp_path))
    assert calls == [
        {"device": "cuda", "compute_type": "float16"},
        {"device": "cpu", "compute_type": "int8"},
    ]
    assert transcriber.last_device == "cpu"


def test_both_model_loads_fail(tmp_path):
    def factory(*_args, **_kwargs):
        raise RuntimeError("load failed")

    with pytest.raises(InternalError, match="model_load_failed"):
        FasterWhisperTranscriber(model_factory=factory).transcribe(_wav(tmp_path))


def test_transcribe_failure_is_classified(tmp_path):
    transcriber = FasterWhisperTranscriber(
        model_factory=lambda *_args, **_kwargs: FakeModel(error=RuntimeError("bad"))
    )
    with pytest.raises(InternalError, match="transcribe_failed"):
        transcriber.transcribe(_wav(tmp_path))


def test_cuda_runtime_failure_keeps_actionable_detail(tmp_path):
    transcriber = FasterWhisperTranscriber(
        model_factory=lambda *_args, **_kwargs: FakeModel(
            error=RuntimeError("cublas64_12.dll is not found")
        ),
        allow_cpu_fallback=False,
    )
    with pytest.raises(ResourceError) as exc:
        transcriber.transcribe(_wav(tmp_path))
    assert "cublas64_12.dll is not found" in exc.value.detail


def test_explicit_model_path_replaces_model_name(tmp_path):
    calls = []
    transcriber = FasterWhisperTranscriber(
        model_path=tmp_path / "offline-model",
        model_factory=lambda ref, **kwargs: calls.append((ref, kwargs)) or FakeModel(),
    )
    transcriber.transcribe(_wav(tmp_path), model_size="turbo")
    assert calls[0][0] == str(tmp_path / "offline-model")


def test_empty_transcript_is_data_error(tmp_path):
    transcriber = FasterWhisperTranscriber(
        model_factory=lambda *_args, **_kwargs: FakeModel(
            segments=[SimpleNamespace(start=0, end=1, text="  ")]
        )
    )
    with pytest.raises(DataError, match="transcript_empty"):
        transcriber.transcribe(_wav(tmp_path))
