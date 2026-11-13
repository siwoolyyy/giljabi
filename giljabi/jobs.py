"""Run registered pipeline stages outside Streamlit's process."""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .store import journey_dir, replace_with_retry

Stage = Callable[[str, Callable[[str], None]], None]
STAGES: dict[str, Stage] = {}


def register_stage(name: str):
    def decorate(func: Stage) -> Stage:
        if not name or name in STAGES:
            raise ValueError(f"Duplicate or empty stage: {name}")
        STAGES[name] = func
        return func
    return decorate


@register_stage("mock")
def _mock_stage(journey: str, progress: Callable[[str], None]) -> None:
    progress("mock 단계 실행 중")
    time.sleep(0.4)
    progress("mock 단계 완료")


@register_stage("mock-error")
def _mock_error_stage(journey: str, progress: Callable[[str], None]) -> None:
    raise RuntimeError("mock stage failed")


def _load_pipeline_stages() -> None:
    """The pipeline module can register additional stages when it is added."""
    if importlib.util.find_spec("giljabi.pipeline") is not None:
        importlib.import_module("giljabi.pipeline")
    importlib.import_module("giljabi.cycle2")


def _status_file(journey: str) -> Path:
    return journey_dir(journey) / "status.json"


def read_status(journey: str) -> dict | None:
    path = _status_file(journey)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _write_status(journey: str, status: dict) -> None:
    path = _status_file(journey)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"status.{os.getpid()}.tmp")
    temp.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    replace_with_retry(temp, path)


def _lock_path(journey: str) -> Path:
    return journey_dir(journey) / ".job.lock"


def _pid_alive(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _recent_pidless_launch(status: dict) -> bool:
    if status.get("state") != "running" or status.get("pid") is not None:
        return False
    try:
        started = datetime.fromisoformat(status["started_at"])
        return (datetime.now(timezone.utc) - started).total_seconds() < 10
    except (KeyError, TypeError, ValueError):
        return False


def start_job(journey: str, stage: str) -> subprocess.Popen:
    """Launch one subprocess per journey; reject a second live launch."""
    _load_pipeline_stages()
    if stage not in STAGES:
        raise ValueError(f"Unknown stage: {stage}")
    folder = journey_dir(journey)
    folder.mkdir(parents=True, exist_ok=True)
    lock = _lock_path(journey)
    try:
        lock.mkdir()
    except FileExistsError:
        current = read_status(journey)
        if current and current.get("state") == "running" and (
            _recent_pidless_launch(current) or _pid_alive(current.get("pid"))
        ):
            raise RuntimeError("A journey job is already running")
        # A previous process died before cleanup. Restore the launch guard.
        try:
            lock.rmdir()
        except FileNotFoundError:
            pass
        try:
            lock.mkdir()
        except FileExistsError as exc:
            raise RuntimeError("A journey job is already running") from exc
    status = {"stage": stage, "message": "시작 중", "started_at": datetime.now(timezone.utc).isoformat(),
              "state": "running", "error": None, "pid": None}
    try:
        _write_status(journey, status)
        env = os.environ.copy()
        env["GILJABI_DATA"] = str(folder.parent)
        creation = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
                    if os.name == "nt" else {"start_new_session": True})
        with (folder / "job.log").open("a", encoding="utf-8") as log:
            proc = subprocess.Popen([sys.executable, "-m", "giljabi.jobs", "run", journey, stage],
                                    cwd=Path(__file__).resolve().parent.parent, stdout=subprocess.DEVNULL,
                                    stderr=log, env=env, **creation)
        status["pid"] = proc.pid
        _write_status(journey, status)
        return proc
    except Exception as exc:
        status.update(state="error", error=str(exc), message="시작 실패")
        _write_status(journey, status)
        lock.rmdir()
        raise


def run_stage(journey: str, stage: str) -> None:
    status = {"stage": stage, "started_at": datetime.now(timezone.utc).isoformat()}
    try:
        # The parent records the child PID before this process changes status.
        for _ in range(250):
            current = read_status(journey)
            if current and current.get("pid") is not None:
                status = current
                break
            time.sleep(0.02)
        status.update(state="running", pid=os.getpid(), error=None)
        _write_status(journey, status)
        _load_pipeline_stages()
        if stage not in STAGES:
            raise ValueError(f"Unknown stage: {stage}")

        def progress(message: str) -> None:
            status["message"] = message
            _write_status(journey, status)

        STAGES[stage](journey, progress)
        status.update(state="done", message="완료")
    except Exception as exc:
        status.update(state="error", message="실패", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        _write_status(journey, status)
        try:
            _lock_path(journey).rmdir()
        except FileNotFoundError:
            pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["run"])
    parser.add_argument("journey")
    parser.add_argument("stage")
    args = parser.parse_args()
    # -m executes this file as __main__; pipeline decorators import the canonical
    # giljabi.jobs module. Run against that same registry instance.
    from giljabi import jobs as registry
    registry.run_stage(args.journey, args.stage)


if __name__ == "__main__":
    main()
