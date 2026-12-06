"""M04 - 语音转写 (适配层 + 协议 + Fake).

Protocol: Transcriber.transcribe(wav_path, model_size) -> List[Segment]
真实实现 (FasterWhisperTranscriber) 见 m04_transcriber_faster_whisper.py (P3 引入).

详见 component spec M04 + product spec FR-005, FR-012.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Protocol, Union

from .entities import Segment


class Transcriber(Protocol):
    """语音转写协议 (抽象层)."""

    def transcribe(
        self,
        wav_path: Union[str, Path],
        *,
        model_size: str = "small",
    ) -> List[Segment]:
        ...


class FakeTranscriber:
    """测试替身: 返回 mock 段列表, 不依赖真实 faster-whisper.

    行为:
    - wav_path 不存在 -> DataError
    - 否则返回 1 段 mock (开始/结束/固定文本)
    """

    MOCK_TEXT = "这是 mock 转写文本, 用于测试 Transcriber 协议."

    def transcribe(
        self,
        wav_path: Union[str, Path],
        *,
        model_size: str = "small",
    ) -> List[Segment]:
        from .exceptions import DataError

        p = Path(wav_path)
        if not p.exists():
            raise DataError("wav_not_found", detail=str(p))
        if p.stat().st_size < 100:
            raise DataError("wav_too_small", detail=f"size={p.stat().st_size}")

        # 简单 mock: 1 段
        return [Segment(start=0.0, end=2.0, text=self.MOCK_TEXT)]


__all__ = ["Transcriber", "FakeTranscriber"]
