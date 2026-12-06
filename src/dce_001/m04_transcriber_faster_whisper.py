"""M04 faster-whisper 生产适配器."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Dict, List, Optional, Union

from opencc import OpenCC

from .entities import Segment
from .exceptions import DataError, InternalError, ResourceError

ModelFactory = Callable[..., object]
TextConverter = Callable[[str], str]
logger = logging.getLogger("dce_001.m04")


class FasterWhisperTranscriber:
    """延迟加载并复用 Whisper 模型；CUDA 失败时回退 CPU int8."""

    def __init__(
        self,
        *,
        device: str = "cuda",
        compute_type: str = "float16",
        model_path: Optional[Path] = None,
        vad_filter: bool = True,
        beam_size: int = 5,
        model_factory: Optional[ModelFactory] = None,
        text_converter: Optional[TextConverter] = None,
        allow_cpu_fallback: bool = True,
    ) -> None:
        self.device = device
        self.compute_type = compute_type
        self.model_path = Path(model_path) if model_path else None
        self.vad_filter = vad_filter
        self.beam_size = beam_size
        self._model_factory = model_factory
        self._text_converter = text_converter or OpenCC("t2s").convert
        self.allow_cpu_fallback = allow_cpu_fallback
        self._models: Dict[str, object] = {}
        self.last_device: Optional[str] = None

    def transcribe(
        self,
        wav_path: Union[str, Path],
        *,
        model_size: str = "small",
    ) -> List[Segment]:
        path = Path(wav_path)
        if not path.is_file():
            raise DataError("wav_not_found", detail=str(path))
        if path.stat().st_size == 0:
            raise DataError("wav_empty", detail=str(path))

        model = self._models.get(model_size)
        if model is None:
            model = self._load_model(model_size)
            self._models[model_size] = model

        try:
            raw_segments, _info = model.transcribe(
                str(path),
                beam_size=self.beam_size,
                vad_filter=self.vad_filter,
                language="zh",
            )
            result = [
                Segment(
                    start=float(segment.start),
                    end=float(segment.end),
                    text=self._text_converter(str(segment.text).strip()),
                )
                for segment in raw_segments
                if str(segment.text).strip()
            ]
        except MemoryError as exc:
            raise ResourceError(
                "transcribe_out_of_memory", detail=_exception_detail(exc)
            ) from exc
        except Exception as exc:
            detail = _exception_detail(exc)
            if _is_cuda_runtime_error(exc):
                raise ResourceError(
                    "cuda_runtime_unavailable",
                    detail=detail,
                ) from exc
            raise InternalError(
                "transcribe_failed", detail=detail
            ) from exc

        if not result:
            raise DataError("transcript_empty")
        return result

    def _load_model(self, model_size: str):
        factory = self._model_factory
        if factory is None:
            from faster_whisper import WhisperModel

            factory = WhisperModel
        model_ref = str(self.model_path) if self.model_path else model_size

        try:
            model = factory(
                model_ref,
                device=self.device,
                compute_type=self.compute_type,
            )
            self.last_device = self.device
            return model
        except Exception as first_exc:
            if self.device == "cpu" or not self.allow_cpu_fallback:
                raise InternalError(
                    "model_load_failed", detail=_exception_detail(first_exc)
                ) from first_exc
            try:
                logger.warning(
                    "CUDA model load failed (%s); falling back to CPU int8",
                    first_exc.__class__.__name__,
                )
                model = factory(
                    model_ref,
                    device="cpu",
                    compute_type="int8",
                )
                self.last_device = "cpu"
                return model
            except Exception as fallback_exc:
                raise InternalError(
                    "model_load_failed",
                    detail=_exception_detail(fallback_exc),
                ) from fallback_exc


def _exception_detail(exc: BaseException, limit: int = 500) -> str:
    message = " ".join(str(exc).split())
    value = f"{exc.__class__.__name__}: {message}" if message else exc.__class__.__name__
    return value[:limit]


def _is_cuda_runtime_error(exc: BaseException) -> bool:
    value = str(exc).lower()
    markers = ("cublas", "cudnn", "cudart", "cuda runtime", "cuda driver")
    return any(marker in value for marker in markers)


__all__ = ["FasterWhisperTranscriber", "ModelFactory"]
