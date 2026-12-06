"""Allow `python -m web` to start the server."""
from __future__ import annotations

import argparse
import sys

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="dce-001-ui",
        description="启动 DCE-001 工作台 (FastAPI 包装层)。",
    )
    parser.add_argument("--host", default="127.0.0.1", help="监听地址 (默认 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="监听端口 (默认 8000)")
    parser.add_argument(
        "--reload",
        action="store_true",
        help="开发模式:代码变更自动重载 (默认 False)",
    )
    args = parser.parse_args()

    print(f"[dce-001-ui] 启动 http://{args.host}:{args.port}", file=sys.stderr)
    uvicorn.run(
        "web.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
