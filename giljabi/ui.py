"""Small persistence and stage helpers used by the Streamlit screens."""
from __future__ import annotations

import os
import re
from copy import deepcopy
from datetime import date
from pathlib import Path
from uuid import uuid4

from .jobs import _write_status, read_status, run_stage, start_job
from .schemas import Plan
from .store import data_root, journey_dir, load_json, save_json


def journeys() -> list[str]:
    root = data_root()
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "record.json").is_file())


def new_journey(goal: str, answers: dict[str, str], engine: str) -> str:
    slug = re.sub(r"[^\w가-힣-]+", "-", goal.strip()).strip("-")[:24] or "journey"
    journey = f"{date.today().isoformat()}-{slug}-{uuid4().hex[:6]}"
    save_json(journey, "record.json", {"goal": goal.strip(), "initial_answers": answers})
    save_json(journey, "settings.json", {"engine": engine})
    return journey


def exists(journey: str, name: str) -> bool:
    return (journey_dir(journey) / name).is_file()


def stage(journey: str, name: str) -> None:
    if os.getenv("GILJABI_SYNC_JOBS") == "1":
        _write_status(journey, {"stage": name, "state": "running", "pid": os.getpid(),
                                "message": "시작 중", "error": None})
        run_stage(journey, name)
    else:
        start_job(journey, name)


def stage_status(journey: str) -> dict | None:
    return read_status(journey)


def confirm_plan(journey: str, edits: dict[str, str] | None = None) -> None:
    plan = deepcopy(load_json(journey, "plan_v2.json", Plan).to_dict())
    for week in plan["weeks"]:
        for item in week["items"]:
            if edits and item["id"] in edits:
                item["content"] = edits[item["id"]].strip()
                if not item["content"]:
                    raise ValueError("계획 항목은 비워둘 수 없습니다")
    save_json(journey, "confirmed_plan.json", Plan.from_dict(plan))


def manifest_rows(journey: str) -> list[dict]:
    root = journey_dir(journey) / "runs"
    if not root.exists():
        return []
    import json
    rows = []
    for path in sorted(root.rglob("*.manifest.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        rows.append({"에이전트": value["agent"], "받은 파일": ", ".join(value["files"]) or "없음",
                     "도구": ", ".join(value["tools"]), "웹": "○" if value["web"] else "✕"})
    return rows


def validation_count(journey: str, *names: str) -> int:
    return sum(load_json(journey, f"validation/{name}.json").get("discarded_count", 0)
               for name in names if exists(journey, f"validation/{name}.json"))


def save_submission(journey: str, week: int, task_id: str, filename: str, content: bytes) -> Path:
    """Store a user submission under its task, never in the generated exercise folder."""
    safe = Path(filename).name
    if safe != filename or safe in {"", ".", ".."}:
        raise ValueError("잘못된 파일 이름")
    target = journey_dir(journey) / "submissions" / f"week{week}" / task_id / safe
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def ensure_results(journey: str, week: int) -> None:
    if not exists(journey, f"results_week{week}.json"):
        save_json(journey, f"results_week{week}.json", [])
