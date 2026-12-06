"""测试 M03 音频下载解码.

注: 实际解码需要 PyAV + 真实视频文件. 测试使用 mock 或 fixture.
"""

import io
import wave
import pytest
from pathlib import Path
from unittest import mock

from dce_001.m03_audio_decoder import download, SAMPLE_RATE, CHANNELS
from dce_001.exceptions import DataError, InternalError


def _make_mock_wav_bytes(duration_sec: float = 1.0) -> bytes:
    """生成 mock WAV bytes (1 通道 16-bit 16kHz)."""
    buf = io.BytesIO()
    n_frames = int(SAMPLE_RATE * duration_sec)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"\x00\x00" * n_frames)  # 静音
    return buf.getvalue()


def test_decode_failed_raises_data_error(tmp_path):
    """av.open 失败 -> DataError."""
    with mock.patch("dce_001.m03_audio_decoder.av.open") as mock_open:
        import av
        # PyAV FileNotFoundError 需要 (code, message, filename, log)
        mock_open.side_effect = av.error.FileNotFoundError(2, "not found", "nonexistent.mp4")
        with pytest.raises(DataError, match="decode_failed"):
            download("nonexistent.mp4", tmp_path / "out.wav")


def test_no_audio_stream_raises_data_error(tmp_path):
    """视频无音频流 -> DataError."""
    with mock.patch("dce_001.m03_audio_decoder.av.open") as mock_open:
        # 模拟 container 无 audio stream
        mock_container = mock.MagicMock()
        mock_container.__enter__ = mock.Mock(return_value=mock_container)
        mock_container.__exit__ = mock.Mock(return_value=False)
        mock_container.streams = []  # 无流
        mock_open.return_value = mock_container
        with pytest.raises(DataError, match="no_audio_stream"):
            download("video_no_audio.mp4", tmp_path / "out.wav")


def test_creates_parent_directory(tmp_path):
    """输出目录不存在时应自动创建."""
    out = tmp_path / "deep" / "nested" / "out.wav"
    with mock.patch("dce_001.m03_audio_decoder.av.open") as mock_open:
        mock_container = mock.MagicMock()
        mock_container.__enter__ = mock.Mock(return_value=mock_container)
        mock_container.__exit__ = mock.Mock(return_value=False)
        # 无 audio stream
        mock_container.streams = []
        mock_open.return_value = mock_container
        with pytest.raises(DataError):
            download("input", out)
    # 父目录已被创建
    assert out.parent.exists()


def test_write_failed_raises_internal_error(tmp_path):
    """wave.open 写失败 -> InternalError (注意: av.open 需返回有 audio stream 的 mock)."""
    with mock.patch("dce_001.m03_audio_decoder.av.open") as mock_open:
        # mock 一个有 audio stream 但其 decode 抛 OSError 的 container
        mock_audio_stream = mock.MagicMock()
        mock_audio_stream.type = "audio"  # 关键: 让 next() 选到
        mock_container = mock.MagicMock()
        mock_container.__enter__ = mock.Mock(return_value=mock_container)
        mock_container.__exit__ = mock.Mock(return_value=False)
        mock_container.streams = [mock_audio_stream]
        # decode 时抛 OSError
        mock_container.decode.side_effect = OSError("disk full during decode")
        mock_open.return_value = mock_container
        with pytest.raises(InternalError, match="write_failed"):
            download("input.mp4", tmp_path / "out.wav")


def test_remote_url_is_downloaded_then_opened_locally_and_deleted(tmp_path):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size):
            yield b"mock-mp4-bytes"

    with mock.patch(
        "dce_001.m03_audio_decoder.requests.get", return_value=Response()
    ), mock.patch("dce_001.m03_audio_decoder.av.open") as mock_open:
        container = mock.MagicMock()
        container.__enter__ = mock.Mock(return_value=container)
        container.__exit__ = mock.Mock(return_value=False)
        container.streams = []
        mock_open.return_value = container

        with pytest.raises(DataError, match="no_audio_stream"):
            download("https://cdn.test/video.mp4", tmp_path / "out.wav")

        opened_path = Path(mock_open.call_args.args[0])
        assert opened_path != Path("https://cdn.test/video.mp4")
        assert not opened_path.exists()


def test_remote_timeout_is_data_error(tmp_path):
    with mock.patch(
        "dce_001.m03_audio_decoder.requests.get",
        side_effect=__import__("requests").Timeout("slow"),
    ):
        with pytest.raises(DataError, match="video_download_failed"):
            download("https://cdn.test/video.mp4", tmp_path / "out.wav")
