from types import SimpleNamespace

from dce_001.m04_transcriber_faster_whisper import FasterWhisperTranscriber


def test_cuda_failure_falls_back_with_warning(tmp_path, caplog):
    wav = tmp_path / "sample.wav"
    wav.write_bytes(b"valid-enough-test-data")
    calls = []

    class CpuModel:
        def transcribe(self, *_args, **_kwargs):
            return iter(
                [SimpleNamespace(start=0.0, end=1.0, text="有效转写")]
            ), None

    def factory(_size, **kwargs):
        calls.append(kwargs)
        if kwargs["device"] == "cuda":
            raise RuntimeError("simulated cuda unavailable")
        return CpuModel()

    transcriber = FasterWhisperTranscriber(model_factory=factory)
    with caplog.at_level("WARNING", logger="dce_001.m04"):
        segments = transcriber.transcribe(wav)

    assert segments[0].text == "有效转写"
    assert transcriber.last_device == "cpu"
    assert calls[-1] == {"device": "cpu", "compute_type": "int8"}
    assert "falling back to CPU int8" in caplog.text
