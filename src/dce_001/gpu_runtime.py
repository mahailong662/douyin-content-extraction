"""CUDA runtime discovery and preflight checks.

The project must not depend on DLLs that happen to exist in one developer's
shell.  This module discovers project/user supplied CUDA directories as well as
the official NVIDIA Python wheels and registers them before CTranslate2 starts.
"""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional


@dataclass(frozen=True)
class CudaRuntimeReport:
    platform: str
    available: bool
    found: Dict[str, str]
    missing: List[str]
    search_dirs: List[str]
    load_errors: Dict[str, str]


def configure_cuda_runtime(
    explicit_path: Optional[Path] = None,
) -> CudaRuntimeReport:
    """Discover and register the CUDA libraries required by CTranslate2.

    Do not eagerly load these libraries with ``ctypes``.  CTranslate2 controls
    its own loading order; preloading cuBLAS/cuDNN can cause a native access
    violation on Windows even though all files are valid.
    """
    system = platform.system()
    required = _required_libraries(system)
    directories = _candidate_directories(explicit_path)

    found: Dict[str, str] = {}
    missing: List[str] = []
    load_errors: Dict[str, str] = {}
    for library in required:
        path = _find_library(library, directories)
        if path:
            found[library] = str(path)
        else:
            missing.append(library)

    if system == "Windows" and found:
        _prepend_to_path(Path(location).parent for location in found.values())

    return CudaRuntimeReport(
        platform=system,
        available=not missing,
        found=found,
        missing=missing,
        search_dirs=[str(path) for path in directories],
        load_errors=load_errors,
    )


def cuda_install_hint(system: Optional[str] = None) -> str:
    system = system or platform.system()
    if system in {"Windows", "Linux"}:
        return '安装 GPU 依赖：pip install ".[gpu]"；然后运行 dce-001 --doctor'
    return "当前平台不支持本项目的 CUDA 自动安装，请使用 --device cpu"


def _required_libraries(system: str) -> List[str]:
    if system == "Windows":
        return [
            "cudart64_12.dll",
            "cublas64_12.dll",
            "cudnn64_9.dll",
            "nvrtc64_120_0.dll",
        ]
    if system == "Linux":
        return [
            "libcudart.so.12",
            "libcublas.so.12",
            "libcudnn.so.9",
            "libnvrtc.so.12",
        ]
    return []


def _candidate_directories(explicit_path: Optional[Path]) -> List[Path]:
    roots: List[Path] = []
    if explicit_path:
        roots.append(Path(explicit_path).expanduser())
    if value := os.environ.get("DCE_CUDA_PATH"):
        roots.append(Path(value).expanduser())
    if value := os.environ.get("CUDA_PATH"):
        roots.append(Path(value).expanduser())

    # Official nvidia-*-cu12 wheels install below site-packages/nvidia/*.
    for entry in sys.path:
        if not entry:
            continue
        nvidia_root = Path(entry) / "nvidia"
        roots.extend(
            nvidia_root / package
            for package in ("cublas", "cuda_runtime", "cudnn", "cuda_nvrtc")
        )

    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry:
            roots.append(Path(entry))

    candidates: List[Path] = []
    for root in roots:
        candidates.extend(
            (root, root / "bin", root / "lib", root / "lib" / "x64")
        )
    return _unique_existing(candidates)


def _unique_existing(paths: Iterable[Path]) -> List[Path]:
    result: List[Path] = []
    seen = set()
    for path in paths:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen and resolved.is_dir():
            seen.add(key)
            result.append(resolved)
    return result


def _prepend_to_path(directories: Iterable[Path]) -> None:
    """Put CUDA wheel directories before inherited PATH entries.

    CTranslate2 loads NVIDIA libraries through the Windows loader.  Updating
    PATH is reliable for this chain, while ``os.add_dll_directory`` alone can
    leave transitive cuDNN/NVRTC loading in an inconsistent state.
    """
    current = os.environ.get("PATH", "").split(os.pathsep)
    cuda_dirs = _unique_existing(directories)
    cuda_keys = {os.path.normcase(str(path)) for path in cuda_dirs}
    remainder = [
        entry
        for entry in current
        if entry and os.path.normcase(str(Path(entry).resolve())) not in cuda_keys
    ]
    os.environ["PATH"] = os.pathsep.join(
        [str(path) for path in cuda_dirs] + remainder
    )


def _find_library(name: str, directories: Iterable[Path]) -> Optional[Path]:
    for directory in directories:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


__all__ = [
    "CudaRuntimeReport",
    "configure_cuda_runtime",
    "cuda_install_hint",
]
