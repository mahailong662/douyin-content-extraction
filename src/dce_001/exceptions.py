"""统一异常类型 (DCE-001).

7 类异常定义, 详见 architecture spec §13.
所有异常继承 DCEError 基类, 便于 except DCEError 一网打尽.
"""

from __future__ import annotations

from typing import Optional


class DCEError(Exception):
    """所有 DCE-001 异常的基类.

    携带 reason 字段 (短字符串, 用于日志/索引/CLI).
    """

    code: str = "DCE_ERROR"

    def __init__(self, reason: str, *, detail: Optional[str] = None) -> None:
        self.reason = reason
        self.detail = detail
        msg = f"{self.code}: {reason}"
        if detail:
            msg += f" ({detail})"
        super().__init__(msg)


class InputError(DCEError):
    """用户输入错误 (URL 非法/.env 缺失等). 不可重试."""

    code = "INPUT_ERROR"


class AuthError(DCEError):
    """鉴权/权限错误 (Cookie 失效). 不可重试; 任务应立即终止 (FR-011)."""

    code = "AUTH_ERROR"


class ExternalError(DCEError):
    """外部依赖临时错误 (网络抖动/4xx/5xx). 可有限重试."""

    code = "EXTERNAL_ERROR"


class DataError(DCEError):
    """数据错误 (音频损坏/格式无法解析). 不可重试; 单 item 失败隔离."""

    code = "DATA_ERROR"


class InternalError(DCEError):
    """内部缺陷 (模型加载失败/磁盘满/权限错). 不可重试; 单 item 失败隔离."""

    code = "INTERNAL_ERROR"


class ResourceError(DCEError):
    """资源错误 (GPU OOM/CPU 不足). 可降级."""

    code = "RESOURCE_ERROR"


class Cancelled(DCEError):
    """用户取消 (SIGINT). 优雅退出."""

    code = "CANCELLED"


__all__ = [
    "DCEError",
    "InputError",
    "AuthError",
    "ExternalError",
    "DataError",
    "InternalError",
    "ResourceError",
    "Cancelled",
]
