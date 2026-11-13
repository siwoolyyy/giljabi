"""Factual task grading; model output never decides completion."""
from __future__ import annotations

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from .schemas import Task, TaskResult


def grade(task: Task, observed: str | int | Path | None, test_dir: Path | None = None,
          timeout: int = 60) -> TaskResult:
    now = datetime.now(timezone.utc).isoformat()
    if task.criterion_type == "test":
        if not task.practice_file or not task.test_file or test_dir is None:
            raise ValueError("Test task requires practice/test files and a directory")
        source = Path(observed) if observed is not None else None
        if source is None or not source.is_file():
            return TaskResult(task.id, False, "0/0", now, "제출 파일 없음")
        import tempfile
        import shutil
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            shutil.copy2(source, run_dir / Path(task.practice_file).name)
            shutil.copy2(test_dir / Path(task.test_file).name, run_dir / Path(task.test_file).name)
            env = {key: value for key, value in os.environ.items()
                   if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}}
            env.update(PYTHONIOENCODING="utf-8", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                       PYTHONDONTWRITEBYTECODE="1")
            report = run_dir / "result.xml"
            try:
                proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                                       f"--rootdir={run_dir}", f"--confcutdir={run_dir}",
                                       f"--junitxml={report}", Path(task.test_file).name],
                                      cwd=run_dir, capture_output=True, text=True, timeout=timeout,
                                      env=env)
                log = (proc.stdout + proc.stderr)[-20000:]
                if report.is_file():
                    root = ET.parse(report).getroot()
                    cases = list(root.iter("testcase"))
                    total = len(cases)
                    skipped = sum(case.find("skipped") is not None for case in cases)
                    passed = sum(not any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
                                 for case in cases)
                else:
                    passed, total, skipped = 0, 0, 0
                return TaskResult(task.id, proc.returncode == 0 and total > 0 and passed == total,
                                  f"{passed}/{total}", now, log, skipped)
            except subprocess.TimeoutExpired:
                return TaskResult(task.id, False, "0/0", now, f"pytest 시간 제한 {timeout}초 초과")
            except ET.ParseError:
                return TaskResult(task.id, False, "0/0", now, "pytest 결과 XML 파싱 실패")
    if task.criterion_type == "count":
        try:
            number = int(observed) if observed is not None else 0
            completed = number >= int(task.criterion_value)
        except (TypeError, ValueError):
            number, completed = 0, False
        return TaskResult(task.id, completed, number, now)
    if task.criterion_type == "upload":
        present = isinstance(observed, (str, Path)) and Path(observed).is_file()
        return TaskResult(task.id, present, str(observed) if present else None, now)
    if task.criterion_type == "text":
        text = str(observed or "")
        minimum = int(task.criterion_value) if str(task.criterion_value).isdigit() else 3
        count = sum(bool(line.strip()) for line in text.splitlines())
        return TaskResult(task.id, count >= minimum, count, now)
    raise ValueError(f"Unknown criterion: {task.criterion_type}")


def grade_and_record(journey: str, week: int, task_id: str,
                     observed: str | int | Path | None, timeout: int = 60) -> TaskResult:
    """Grade one submission and persist its factual result for weekly adjustment."""
    from .schemas import TaskSheet
    from .store import journey_dir, load_json, save_json

    sheet = load_json(journey, f"tasks_week{week}.json", TaskSheet)
    task = next((item for item in sheet.tasks if item.id == task_id), None)
    if task is None:
        raise KeyError(task_id)
    result = grade(task, observed, journey_dir(journey) / "exercises" / f"week{week}", timeout)
    name = f"results_week{week}.json"
    path = journey_dir(journey) / name
    results = load_json(journey, name) if path.exists() else []
    results = [item for item in results if item["task_id"] != task_id]
    results.append(result.to_dict())
    save_json(journey, name, results)
    return result
