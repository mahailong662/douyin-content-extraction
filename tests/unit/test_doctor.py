from dce_001 import doctor
from dce_001.gpu_runtime import CudaRuntimeReport


def test_cpu_doctor_does_not_require_cuda_or_cookie():
    ok, report = doctor.build_doctor_report(device="cpu")
    assert ok is True
    assert "CPU 模式无需 CUDA" in report


def test_cuda_doctor_gives_install_hint(monkeypatch):
    monkeypatch.setattr(
        doctor,
        "configure_cuda_runtime",
        lambda _path: CudaRuntimeReport(
            platform="Windows",
            available=False,
            found={},
            missing=["cublas64_12.dll"],
            search_dirs=[],
            load_errors={"cublas64_12.dll": "not found"},
        ),
    )
    ok, report = doctor.build_doctor_report(device="cuda")
    assert ok is False
    assert 'pip install ".[gpu]"' in report
