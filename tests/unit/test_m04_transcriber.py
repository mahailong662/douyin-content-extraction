"""测试 M04 Transcriber 协议 + FakeTranscriber."""

import io
import wave
import pytest
from pathlib import Path

from dce_001.m04_transcriber import Transcriber, FakeTranscriber
from dce_001.entities import Segment
from dce_001.exceptions import DataError


def _make_wav(path: Path, duration_sec: float = 1.0) -> Path:
    """生成测试 wav 文件 (16kHz mono, 大于 100 字节)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * int(16000 * duration_sec))
    return path


def test_fake_transcriber_is_protocol_compatible():
    """FakeTranscriber 满足 Transcriber 协议 (duck typing)."""
    fake = FakeTranscriber()
    # 应有 transcribe 方法, 接受 wav_path + model_size
    assert hasattr(fake, "transcribe")
    assert callable(fake.transcribe)


def test_fake_transcriber_returns_segments(tmp_path):
    wav = _make_wav(tmp_path / "test.wav")
    fake = FakeTranscriber()
    segments = fake.transcribe(wav, model_size="small")
    assert isinstance(segments, list)
    assert len(segments) >= 1
    s = segments[0]
    assert isinstance(s, Segment)
    assert s.start >= 0
    assert s.end > s.start
    assert s.text


def test_fake_transcriber_raises_for_missing_wav(tmp_path):
    fake = FakeTranscriber()
    with pytest.raises(DataError, match="wav_not_found"):
        fake.transcribe(tmp_path / "nonexistent.wav")


def test_fake_transcriber_raises_for_too_small_wav(tmp_path):
    tiny = tmp_path / "tiny.wav"
    tiny.parent.mkdir(parents=True, exist_ok=True)
    tiny.write_bytes(b"x" * 50)  # < 100 字节
    fake = FakeTranscriber()
    with pytest.raises(DataError, match="wav_too_small"):
        fake.transcribe(tiny)


def test_fake_transcriber_model_size_ignored():
    """Fake 不真正用 model_size, 但应接受参数 (协议一致)."""
    fake = FakeTranscriber()
    # 创建 wav
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        path = Path(f.name)
    _make_wav(path)
    for size in ("tiny", "base", "small", "medium", "large-v3"):
        segs = fake.transcribe(path, model_size=size)
        assert len(segs) >= 1
    path.unlink()
