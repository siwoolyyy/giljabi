"""Small persistence and stage helpers used by the Streamlit screens."""
from __future__ import annotations

import os
import re
import shutil
from copy import deepcopy
from datetime import date
from pathlib import Path
from uuid import uuid4

from .engine import DEFAULT_LINEUP
from .jobs import (_pid_alive, _recent_pidless_launch, _write_status,
                   read_status, run_stage, start_job)
from .schemas import Plan
from .store import data_root, journey_dir, load_json, save_json


def journeys() -> list[str]:
    root = data_root()
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "record.json").is_file())


def new_journey(goal: str, answers: dict[str, str], engine: str,
                lineup: dict[str, str] | None = None) -> str:
    slug = re.sub(r"[^\w가-힣-]+", "-", goal.strip()).strip("-")[:24] or "journey"
    journey = f"{date.today().isoformat()}-{slug}-{uuid4().hex[:6]}"
    save_json(journey, "record.json", {"goal": goal.strip(), "initial_answers": answers})
    settings: dict = {"engine": engine}
    if engine == "claude-code+codex":
        settings["lineup"] = {**DEFAULT_LINEUP, **(lineup or {})}
    save_json(journey, "settings.json", settings)
    return journey


def exists(journey: str, name: str) -> bool:
    return (journey_dir(journey) / name).is_file()


_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def stage(journey: str, name: str, *, background: bool = False) -> None:
    if os.getenv("GILJABI_SYNC_JOBS") == "1" and not background:
        _write_status(journey, {"stage": name, "state": "running", "pid": os.getpid(),
                                "message": "시작 중", "error": None})
        run_stage(journey, name)
    else:
        start_job(journey, name)


def stage_status(journey: str) -> dict | None:
    status = read_status(journey)
    if status and status.get("state") == "running" and not (
        _recent_pidless_launch(status) or _pid_alive(status.get("pid"))
    ):
        return {**status, "state": "error", "error": "작업이 중단되었습니다. 다시 시도해 주세요.",
                "message": "중단됨"}
    return status


def confirm_plan(journey: str, edits: dict[str, str] | None = None, *, cycle: int = 1) -> None:
    source = "plan_v2.json" if cycle == 1 else f"plan_v2_c{cycle}.json"
    target = "confirmed_plan.json" if cycle == 1 else f"confirmed_plan_c{cycle}.json"
    plan = deepcopy(load_json(journey, source, Plan).to_dict())
    for week in plan["weeks"]:
        for item in week["items"]:
            if edits and item["id"] in edits:
                item["content"] = edits[item["id"]].strip()
                if not item["content"]:
                    raise ValueError("계획 항목은 비워둘 수 없습니다")
    save_json(journey, target, Plan.from_dict(plan))


def practice_journey(source: str) -> str:
    """Clone a journey for synthetic outcomes without touching real results."""
    original = journey_dir(source)
    if not (original / "tasks_week1.json").is_file():
        raise ValueError("과제가 만들어진 여정만 연습할 수 있습니다")
    practice = f"practice-{uuid4().hex[:12]}"
    target = journey_dir(practice)
    shutil.copytree(original, target, ignore=shutil.ignore_patterns(
        "runs", "private", "submissions", ".job.lock", "job.log", "status.json",
        "results_week*.json", "conditions.json", "week1_summary.json", "week1_facts.json",
        "tasks_week2.json", "path_history.json", "path_entry.json", "next_two_weeks.json",
        "next_plan.json", "*_c2.json", "research_c2_approved.json", "cycle_state.json"))
    record = load_json(practice, "record.json")
    record["goal"] += " (연습용 여정)"
    save_json(practice, "record.json", record)
    save_json(practice, "settings.json", {"engine": "mock", "practice": True,
                                          "source_journey": source})
    return practice


def manifest_rows(journey: str) -> list[dict]:
    root = journey_dir(journey) / "runs"
    if not root.exists():
        return []
    import json
    rows = []
    for path in sorted(root.rglob("*.manifest.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        rows.append({"에이전트": value["agent"], "엔진": value.get("engine", ""),
                     "받은 파일": ", ".join(value["files"]) or "없음",
                     "도구": ", ".join(value["tools"]), "웹": "○" if value["web"] else "✕",
                     "읽기 제한": "작업 폴더만" if value.get("restricted", True) else "제한 없음"})
    return rows


def validation_count(journey: str, *names: str) -> int:
    return sum(load_json(journey, f"validation/{name}.json").get("discarded_count", 0)
               for name in names if exists(journey, f"validation/{name}.json"))


def save_submission(journey: str, week: int, task_id: str, filename: str, content: bytes) -> Path:
    """Store a user submission under its task, never in the generated exercise folder."""
    safe = Path(filename).name
    if (not _TASK_ID.fullmatch(task_id) or safe != filename or safe in {"", ".", ".."}
            or week < 1):
        raise ValueError("잘못된 파일 이름")
    root = journey_dir(journey).resolve()
    target = (root / "submissions" / f"week{week}" / task_id / safe).resolve()
    if not target.is_relative_to(root):
        raise ValueError("여정 밖에 제출할 수 없습니다")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def ensure_results(journey: str, week: int) -> None:
    if not exists(journey, f"results_week{week}.json"):
        save_json(journey, f"results_week{week}.json", [])


# No \b: Korean particles ("F2를") are word characters, so \b would miss them.
_REF = re.compile(r"(?<![A-Za-z0-9])[FR][1-9][0-9]*(?![0-9])")


def _plan_refs(plan: Plan, prefix: str) -> int:
    return len({ref for week in plan.weeks for item in week.items
                for ref in item.evidence_refs if ref.startswith(prefix)})


def comparison_rows(baseline: dict, guide: Plan, pens: list) -> list[dict]:
    """Fact-only comparison between the single agent and the separated reviewers."""
    single = Plan.from_dict(baseline["revised_plan"])
    notes = [note for note in baseline.get("self_review", []) if isinstance(note, str)]
    items = lambda plan: [item for week in plan.weeks for item in week.items]
    rows = [
        ("계획 항목 수", len(items(single)), len(items(guide))),
        ("근거로 쓴 내 기록(F) 수", _plan_refs(single, "F"), _plan_refs(guide, "F")),
        ("근거로 쓴 조사 결과(R) 수", _plan_refs(single, "R"), _plan_refs(guide, "R")),
        ("검토 지적 수", len(notes), len(pens)),
        ("근거 번호가 붙은 지적", sum(bool(_REF.search(note)) for note in notes),
         sum(bool(pen.evidence_refs) for pen in pens)),
        ("어떤 지적을 반영했는지 표시된 항목", 0,
         sum(bool(item.applied_red_pens) for item in items(guide))),
    ]
    return [{"비교": name, "단일 에이전트": str(left), "길잡이": str(right)} for name, left, right in rows]
