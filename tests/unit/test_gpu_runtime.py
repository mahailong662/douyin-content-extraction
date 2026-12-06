from pathlib import Path

from dce_001 import gpu_runtime


def test_discovers_nvidia_wheel_directories(monkeypatch, tmp_path):
    site_packages = tmp_path / "site-packages"
    names = (
        "cudart64_12.dll",
        "cublas64_12.dll",
        "cudnn64_9.dll",
        "nvrtc64_120_0.dll",
    )
    locations = (
        site_packages / "nvidia" / "cuda_runtime" / "bin",
        site_packages / "nvidia" / "cublas" / "bin",
        site_packages / "nvidia" / "cudnn" / "bin",
        site_packages / "nvidia" / "cuda_nvrtc" / "bin",
    )
    for directory, name in zip(locations, names):
        directory.mkdir(parents=True)
        (directory / name).write_bytes(b"test")

    monkeypatch.setattr(gpu_runtime.platform, "system", lambda: "Windows")
    monkeypatch.setattr(gpu_runtime.sys, "path", [str(site_packages)])
    report = gpu_runtime.configure_cuda_runtime()
    assert report.available is True
    assert set(report.found) == set(names)


def test_reports_missing_cuda_libraries(monkeypatch, tmp_path):
    monkeypatch.setattr(gpu_runtime.platform, "system", lambda: "Windows")
    monkeypatch.setattr(gpu_runtime.sys, "path", [])
    monkeypatch.setenv("PATH", str(tmp_path))

    report = gpu_runtime.configure_cuda_runtime()
    assert report.available is False
    assert "cublas64_12.dll" in report.missing
