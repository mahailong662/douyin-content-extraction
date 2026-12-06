"""Human-readable installation diagnostics."""

from __future__ import annotations

import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Optional

from .gpu_runtime import configure_cuda_runtime, cuda_install_hint


def build_doctor_report(
    *,
    device: str,
    model_path: Optional[Path] = None,
    cuda_path: Optional[Path] = None,
) -> tuple[bool, str]:
    lines = [
        "DCE-001 环境检查",
        f"Python: {platform.python_version()} ({sys.executable})",
        f"系统: {platform.system()} {platform.machine()}",
        f"设备: {device}",
        f"faster-whisper: {_package_version('faster-whisper')}",
        f"ctranslate2: {_package_version('ctranslate2')}",
    ]

    model_ok = True
    if model_path:
        required = ("model.bin", "config.json", "tokenizer.json")
        missing = [name for name in required if not (model_path / name).is_file()]
        model_ok = not missing
        lines.append(f"本地模型: {model_path}")
        lines.append(
            "本地模型状态: "
            + ("可用" if model_ok else f"缺少 {', '.join(missing)}")
        )
    else:
        lines.append("模型来源: 模型名称（首次使用时由 faster-whisper 下载并缓存）")

    if device == "cpu":
        lines.append("CUDA: 未启用（CPU 模式无需 CUDA）")
        lines.append("结论: " + ("可运行" if model_ok else "需要修复"))
        return model_ok, "\n".join(lines)

    cuda = configure_cuda_runtime(cuda_path)
    for name, location in cuda.found.items():
        lines.append(f"CUDA {name}: {location}")
    if cuda.missing:
        lines.append(f"CUDA 缺失: {', '.join(cuda.missing)}")
        lines.append(cuda_install_hint(cuda.platform))
    lines.append("结论: " + ("可运行" if cuda.available and model_ok else "需要修复"))
    return cuda.available and model_ok, "\n".join(lines)


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "未安装"


__all__ = ["build_doctor_report"]
