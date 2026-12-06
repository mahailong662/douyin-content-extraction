"""DCE-001 UI: a thin FastAPI wrapper around the existing DCE-001 CLI.

Does not touch DCE-001's Python code. Spawns `python -m dce_001` as a
subprocess with PYTHONUNBUFFERED=1 and streams its stdout to the browser
over Server-Sent Events.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

# --- Paths -----------------------------------------------------------------
# web/ lives inside the DCE-001 project; resolve project root from here.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATE_DIR = PROJECT_ROOT / "state"
OUTPUT_DIR = PROJECT_ROOT / "output"
LOGS_DIR = PROJECT_ROOT / "logs"
SRC_DIR = PROJECT_ROOT / "src"

# The DCE-001 CLI (and its full deps including GPU stack) lives in this
# project's .venv. FastAPI itself runs under the managed interpreter but
# delegates dce_001 subprocesses to the venv interpreter so that the GPU
# runtime DLLs (cuda, cublas, cudnn) are visible to faster-whisper.
VENV_PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
DCE_PYTHON = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable


def _monitor_manager():
    from dce_001.m08_monitor_manager import MonitorManager
    return MonitorManager(STATE_DIR / "monitors.json")


def _import_monitor():
    from dce_001 import m01_url_parser
    from dce_001.m08_monitor_manager import MonitorManager
    return m01_url_parser, MonitorManager


def _subprocess_env() -> dict[str, str]:
    """Build env for spawning dce_001.

    Inject PYTHONPATH=src so the dce_001 package is importable without
    requiring `pip install -e .` to have succeeded (WorkBuddy's safe-delete
    shim makes editable installs unreliable in this workspace).
    """
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    existing = env.get("PYTHONPATH", "")
    src = str(SRC_DIR)
    parts = [p for p in existing.split(os.pathsep) if p]
    if src not in parts:
        parts.insert(0, src)
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env

# --- App -------------------------------------------------------------------
app = FastAPI(
    title="DCE-001 UI",
    version="0.4.0",
    description="Web UI for DCE-001 douyin content extraction (wraps CLI).",
)


# --- In-memory task registry ----------------------------------------------
@dataclass
class TaskHandle:
    task_id: str
    pid: int
    proc: asyncio.subprocess.Process
    lines: deque[str] = field(default_factory=lambda: deque(maxlen=2000))
    finished: bool = False
    returncode: Optional[int] = None
    dce_task_id: Optional[str] = None
    url: str = ""
    max_items: Optional[int] = None
    started_at: float = field(default_factory=lambda: __import__("time").time())
    subscribers: set[asyncio.Queue] = field(default_factory=set)


TASKS: dict[str, TaskHandle] = {}


# --- Models ----------------------------------------------------------------
class CreateTaskRequest(BaseModel):
    url: str = Field(..., min_length=1, description="抖音博主主页 URL 或 sec_uid")
    max_items: Optional[int] = Field(
        default=5,
        ge=0,
        le=10_000,
        description="仅处理前 N 条;0 表示全部 (不传 --max-items)",
    )


# --- Helpers ---------------------------------------------------------------
async def _run_dce_001(task: TaskHandle) -> None:
    """Read and broadcast output from the process already started by the API."""
    proc = task.proc

    assert proc.stdout is not None
    while True:
        raw = await proc.stdout.readline()
        if not raw:
            break
        line = raw.decode("utf-8", errors="replace")
        text = line.rstrip("\n")
        task.lines.append(text)
        # detect DCE-001 task_id from its log output (best-effort)
        if task.dce_task_id is None and "task_id" in text.lower():
            # e.g. "[task a1f2b3c4] ..."
            import re
            m = re.search(r"task[_ ]?id[: =\]]+([A-Za-z0-9_-]+)", text, re.I)
            if m:
                task.dce_task_id = m.group(1)
        await _broadcast(task, "log", text)

    returncode = await proc.wait()
    task.returncode = returncode
    task.finished = True

    # Fallback: pick the most recent state file
    if task.dce_task_id is None and STATE_DIR.exists():
        try:
            latest = max(
                STATE_DIR.glob("*.json"),
                key=lambda p: p.stat().st_mtime,
                default=None,
            )
            if latest is not None:
                task.dce_task_id = latest.stem
        except Exception:
            pass

    await _broadcast(
        task,
        "done",
        json.dumps(
            {
                "returncode": returncode,
                "dce_task_id": task.dce_task_id,
            }
        ),
    )


async def _broadcast(task: TaskHandle, event: str, data: str) -> None:
    for q in list(task.subscribers):
        try:
            q.put_nowait({"event": event, "data": data})
        except asyncio.QueueFull:  # pragma: no cover
            pass


# --- API endpoints ---------------------------------------------------------
@app.get("/api/doctor")
async def doctor() -> dict[str, Any]:
    """Run `python -m dce_001 --doctor` and return its tail + exit code."""
    proc = await asyncio.create_subprocess_exec(
        DCE_PYTHON,
        "-m",
        "dce_001",
        "--doctor",
        cwd=str(PROJECT_ROOT),
        env=_subprocess_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    assert proc.stdout is not None
    output: list[str] = []
    while True:
        raw = await proc.stdout.readline()
        if not raw:
            break
        line = raw.decode("utf-8", errors="replace").rstrip("\n")
        output.append(line)
    rc = await proc.wait()
    # tail last ~2KB
    tail = "\n".join(output)
    if len(tail) > 2000:
        tail = tail[-2000:]
    return {
        "ok": rc == 0,
        "exit_code": rc,
        "output": tail,
        "lines": output[-40:],  # last 40 lines for the UI
    }


@app.get("/api/tasks")
async def list_tasks() -> list[dict[str, Any]]:
    """List all DCE-001 tasks persisted in state/*.json, newest first."""
    if not STATE_DIR.exists():
        return []
    items: list[tuple[float, dict]] = []
    for p in STATE_DIR.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            items.append((p.stat().st_mtime, data))
        except Exception:
            continue
    items.sort(key=lambda x: x[0], reverse=True)
    out: list[dict[str, Any]] = []
    for _, data in items:
        # dce-001 writes the raw list to state["items"]; aggregate counts here.
        raw_items = data.get("items") or []
        states = [it.get("process_state") for it in raw_items]
        total = len(raw_items) or data.get("total", 0)
        done = sum(1 for s in states if s == "SUCCESS")
        failed = sum(1 for s in states if s and s.startswith("FAILED"))
        skipped = sum(1 for s in states if s == "SKIPPED")
        out.append(
            {
                "task_id": data.get("task_id") or p.stem,
                "creator_sec_uid": data.get("creator_sec_uid") or data.get("sec_uid"),
                "created_at": data.get("created_at"),
                "status": data.get("status", "unknown"),
                "total": total,
                "done": done,
                "failed": failed,
                "skipped": skipped,
            }
        )
    return out


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str) -> dict[str, Any]:
    """Return full DCE-001 state file for a single task."""
    p = STATE_DIR / f"{task_id}.json"
    if not p.exists():
        raise HTTPException(404, "task not found")
    return json.loads(p.read_text(encoding="utf-8"))


@app.get("/api/output")
async def list_output() -> list[dict[str, Any]]:
    """List per-video Markdown files in output/, newest first.

    Filters out task_index.md so the UI shows real transcripts only.
    Each entry includes the parsed title and first paragraph (if any) so the UI
    can show a preview without rendering the full markdown.
    """
    if not OUTPUT_DIR.exists():
        return []
    items: list[tuple[float, Path]] = []
    for p in OUTPUT_DIR.rglob("*.md"):
        # task_index.md is the per-task summary, not a per-video transcript.
        if p.name == "task_index.md":
            continue
        items.append((p.stat().st_mtime, p))
    items.sort(key=lambda x: x[0], reverse=True)
    out = []
    for mtime, p in items[:200]:  # cap at 200
        try:
            text = p.read_text(encoding="utf-8")
            # parse first H1 as title
            title = ""
            for line in text.splitlines():
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
            # path under output/ is always <sec_uid>/<media_id>.md
            rel = p.relative_to(OUTPUT_DIR)
            sec_uid = rel.parts[0] if len(rel.parts) >= 2 else ""
            media_id = p.stem  # file name without .md
            out.append(
                {
                    "path": str(p.relative_to(PROJECT_ROOT)),
                    "sec_uid": sec_uid,
                    "media_id": media_id,
                    "title": title or p.stem,
                    "size": p.stat().st_size,
                    "mtime": mtime,
                }
            )
        except Exception:
            continue
    return out


@app.get("/api/output/raw")
async def raw_output(sec_uid: str, media_id: str) -> JSONResponse:
    """Return raw markdown for a single video.

    `sec_uid` and `media_id` are taken from query params (each only contains
    URL-safe characters so we sidestep the Windows backslash / %5C escape
    trap that breaks `path=` style endpoints).
    """
    # defence in depth: reject any path-traversal-ish input
    if "/" in sec_uid or "\\" in sec_uid or ".." in sec_uid:
        raise HTTPException(400, "invalid sec_uid")
    if "/" in media_id or "\\" in media_id or ".." in media_id or not media_id.endswith(".md"):
        raise HTTPException(400, "invalid media_id")
    p = (OUTPUT_DIR / sec_uid / media_id).resolve()
    if not str(p).startswith(str(OUTPUT_DIR.resolve())):
        raise HTTPException(400, "path outside output/")
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "file not found")
    return JSONResponse({"content": p.read_text(encoding="utf-8")})


@app.post("/api/tasks")
async def create_task(req: CreateTaskRequest) -> dict[str, Any]:
    """Spawn `python -m dce_001 --url <url> [--max-items N]` and stream it."""
    args = ["--url", req.url]
    if req.max_items and req.max_items > 0:
        args += ["--max-items", str(req.max_items)]

    # Pre-allocate task_id; we don't know DCE-001's internal id yet.
    proc = await asyncio.create_subprocess_exec(
        DCE_PYTHON,
        "-m",
        "dce_001",
        *args,
        cwd=str(PROJECT_ROOT),
        env=_subprocess_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    task_id = f"pid-{proc.pid}"
    handle = TaskHandle(
        task_id=task_id,
        pid=proc.pid,
        proc=proc,
        url=req.url,
        max_items=req.max_items,
    )
    TASKS[task_id] = handle
    asyncio.create_task(_run_dce_001(handle))
    return {
        "task_id": task_id,
        "pid": proc.pid,
        "max_items": req.max_items or 0,
        "started_at": handle.started_at,
    }


@app.get("/api/tasks/{task_id}/stream")
async def stream_task(task_id: str, request: Request):
    """SSE: stream log lines + 'done' event for a task spawned via /api/tasks."""
    handle = TASKS.get(task_id)
    if handle is None:
        raise HTTPException(404, "task not found (only valid for in-flight tasks)")

    queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
    handle.subscribers.add(queue)

    async def event_gen():
        try:
            # replay already-collected lines first
            for line in list(handle.lines):
                yield {"event": "log", "data": line}
            sent_existing = len(handle.lines)
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=2.0)
                except asyncio.TimeoutError:
                    if handle.finished and sent_existing >= len(handle.lines):
                        break
                    continue
                yield item
                if item.get("event") == "done":
                    break
                if item.get("event") == "log":
                    sent_existing += 1
        finally:
            handle.subscribers.discard(queue)

    return EventSourceResponse(event_gen())


# --- Page redirects --------------------------------------------------------
# HTML pages live as app.html / task.html on disk. We expose them at the
# prettier /app and /task URLs so the navigation links in index.html stay
# terse. These routes MUST be registered before the static-files mount
# below, otherwise the catch-all will swallow them with a 404.
from fastapi.responses import RedirectResponse  # noqa: E402


@app.get("/app", include_in_schema=False)
async def app_page() -> RedirectResponse:
    return RedirectResponse(url="/app.html", status_code=307)


@app.get("/task", include_in_schema=False)
async def task_page() -> RedirectResponse:
    return RedirectResponse(url="/task.html", status_code=307)


@app.get("/monitor", include_in_schema=False)
async def monitor_page() -> RedirectResponse:
    return RedirectResponse(url="/monitor.html", status_code=307)


# --- Monitor API -----------------------------------------------------------
MONITOR_FILE = STATE_DIR / "monitors.json"


@app.get("/api/monitor")
async def list_monitors() -> list[dict[str, Any]]:
    """List all monitored creators."""
    if not MONITOR_FILE.exists():
        return []
    try:
        data = json.loads(MONITOR_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    creators = data.get("creators", [])
    return [
        {
            "url": c.get("url", ""),
            "sec_uid": c.get("sec_uid", ""),
            "display_name": c.get("display_name", ""),
            "added_at": c.get("added_at"),
            "last_checked_at": c.get("last_checked_at"),
            "last_video_id": c.get("last_video_id"),
        }
        for c in creators
    ]


class AddMonitorRequest(BaseModel):
    url: str = Field(..., min_length=1, description="博主主页 URL")


@app.post("/api/monitor")
async def add_monitor(req: AddMonitorRequest) -> dict[str, Any]:
    """Add a creator to the monitor list (in-process, no subprocess)."""
    try:
        m01_url_parser, MonitorManager = _import_monitor()
        mgr = MonitorManager(STATE_DIR / "monitors.json")
        creator = mgr.add(req.url)
        return {"ok": True, "message": f"已添加监控: {creator.sec_uid}"}
    except Exception as e:
        raise HTTPException(400, detail=str(e))


class RemoveMonitorRequest(BaseModel):
    url: str = Field(..., min_length=1, description="博主主页 URL")


@app.delete("/api/monitor")
async def remove_monitor(url: str) -> dict[str, Any]:
    """Remove a creator from the monitor list (in-process, no subprocess)."""
    try:
        m01_url_parser, MonitorManager = _import_monitor()
        mgr = MonitorManager(STATE_DIR / "monitors.json")
        creator = mgr.remove(url)
        return {"ok": True, "message": f"已取消监控: {creator.sec_uid}"}
    except Exception as e:
        raise HTTPException(400, detail=str(e))


@app.post("/api/monitor/run")
async def run_monitor() -> dict[str, Any]:
    """Run a monitor check now."""
    proc = await asyncio.create_subprocess_exec(
        DCE_PYTHON,
        "-m", "dce_001",
        "--monitor",
        cwd=str(PROJECT_ROOT),
        env=_subprocess_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    assert proc.stdout is not None
    output: list[str] = []
    while True:
        raw = await proc.stdout.readline()
        if not raw:
            break
        text = raw.decode("utf-8", errors="replace").rstrip("\n")
        output.append(text)
    rc = await proc.wait()
    return {
        "ok": rc == 0,
        "exit_code": rc,
        "output": output[-40:],  # last 40 lines
    }


# --- Static files ---------------------------------------------------------
# Mount last so /api/* wins.
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
