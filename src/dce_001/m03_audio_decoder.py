"""M03 - 音频下载与解码.

从视频源 (本地或 URL) 抽取音频, 重采样到 16kHz mono, 写 WAV 文件.
PyAV 直接读输入, 不下载中间 mp4.

详见 component spec M03 + product spec FR-004.
"""

from __future__ import annotations

import os
import logging
import tempfile
import time
import wave
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Union

import av
import requests

from .exceptions import DataError, InternalError


SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2  # 16-bit
logger = logging.getLogger("dce_001.m03")


def download(video_url: str, out_path: Union[str, Path]) -> Path:
    """从视频源抽音频, 写 16kHz mono WAV 到 out_path.

    Args:
        video_url: 视频源 URL 或本地路径 (av.open 都接受)
        out_path: 目标 wav 文件路径

    Returns:
        实际写入的路径 (out_path)

    Raises:
        DataError: 下载/解码失败
        InternalError: 文件写入失败
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    source_kind = (
        "remote"
        if video_url.lower().startswith(("http://", "https://"))
        else "local"
    )
    logger.info(f"M03_AUDIO start source={source_kind}")

    try:
        with _materialize_source(video_url) as source_path:
            with av.open(str(source_path)) as container:
                audio_stream = next(
                    (s for s in container.streams if s.type == "audio"),
                    None,
                )
                if audio_stream is None:
                    raise DataError("no_audio_stream")

                resampler = av.AudioResampler(
                    format="s16",
                    layout="mono",
                    rate=SAMPLE_RATE,
                )

                with wave.open(str(out_path), "wb") as wf:
                    wf.setnchannels(CHANNELS)
                    wf.setsampwidth(SAMPLE_WIDTH)
                    wf.setframerate(SAMPLE_RATE)

                    for frame in container.decode(audio_stream):
                        for resampled in resampler.resample(frame):
                            wf.writeframes(resampled.to_ndarray().tobytes())
    except (av.error.FileNotFoundError, av.error.InvalidDataError) as e:
        raise DataError("decode_failed", detail=f"{type(e).__name__}: {str(e)[:80]}")
    except av.error.FFmpegError as e:
        raise DataError("ffmpeg_error", detail=f"{type(e).__name__}: {str(e)[:80]}")
    except OSError as e:
        raise InternalError("write_failed", detail=f"{type(e).__name__}: {str(e)[:80]}")

    logger.info(
        f"M03_AUDIO finish elapsed={time.perf_counter() - started:.1f}s "
        f"wav_bytes={out_path.stat().st_size}"
    )
    return out_path


@contextmanager
def _materialize_source(video_url: str) -> Iterator[Path]:
    """远程 URL 限时下载为临时文件；本地路径直接透传."""
    if not video_url.lower().startswith(("http://", "https://")):
        yield Path(video_url)
        return

    temp_path = None
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.douyin.com/",
    }
    try:
        started = time.perf_counter()
        logger.info(
            "M03_DOWNLOAD start timeout_connect=10s timeout_read=60s"
        )
        with requests.get(
            video_url,
            headers=headers,
            stream=True,
            timeout=(10, 60),
            allow_redirects=True,
        ) as response:
            response.raise_for_status()
            with tempfile.NamedTemporaryFile(
                mode="wb",
                suffix=".mp4",
                delete=False,
            ) as temp:
                temp_path = Path(temp.name)
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        temp.write(chunk)
        if temp_path is None or temp_path.stat().st_size == 0:
            raise DataError("video_download_empty")
        logger.info(
            f"M03_DOWNLOAD finish elapsed={time.perf_counter() - started:.1f}s "
            f"video_bytes={temp_path.stat().st_size}"
        )
        yield temp_path
    except requests.RequestException as exc:
        raise DataError(
            "video_download_failed",
            detail=exc.__class__.__name__,
        ) from exc
    finally:
        if temp_path is not None:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


__all__ = ["download", "SAMPLE_RATE", "CHANNELS"]
