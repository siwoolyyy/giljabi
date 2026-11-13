"""Isolated stages and deterministic post checks for a two week journey."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from . import mock_data, prompts
from .engine import make_llm
from .isolation import prepare_run
from .jobs import register_stage
from .schemas import (FootprintReport, Plan, PlanItem, RedPenReport, ResearchReport,
                      TaskSheet, TaskResult, WeekSummary, PathEntry)
from .store import journey_dir, load_json, save_json

Progress = Callable[[str], None]
READ_WRITE = ["Read", "Write"]
WEB_WRITE = ["WebSearch", "WebFetch", "Write"]


def _engine(journey: str) -> str:
    path = journey_dir(journey) / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")).get("engine", "mock") if path.exists() else "mock"


def _invoke(journey: str, agent: str, files: list[str], schema: dict, fallback: dict,
            *, web: bool = False, user: str = "") -> tuple[dict, list[str]]:
    mode = _engine(journey)
    tools = WEB_WRITE if web else READ_WRITE
    workspace = prepare_run(journey, agent, files, tools, web, mode, restricted=True)
    if web and files:
        raise ValueError("Web researcher must receive no files")
    instruction = prompts.COMMON + "\n" + prompts.PROMPTS[agent]
    request = user if web else "받은 파일을 읽고 JSON 스키마에 맞는 결과를 작성하라. " + user
    result = make_llm(mode).json(instruction, request, schema, fallback, workspace,
                                 tools=tools, restricted=True, web=web)
    if result.error:
        raise RuntimeError(f"{agent}: {result.error}")
    (workspace / "output.json").write_text(json.dumps(result.output, ensure_ascii=False, indent=2), encoding="utf-8")
    save_json(journey, f"audit/{agent}-{workspace.parent.name}.json", {
        "agent": agent, "run": workspace.parent.name, "error": result.error,
        "fetched_urls": result.fetched_urls, "searched_queries": result.searched_queries})
    return result.output, (mock_data.URLS if web and mode == "mock" else result.fetched_urls)


def _discard(journey: str, stage: str, reasons: list[dict]) -> None:
    save_json(journey, f"validation/{stage}.json", {"discarded_count": len(reasons), "discarded": reasons})


def _report_ids(journey: str) -> tuple[set[str], set[str]]:
    footprints = load_json(journey, "footprint.json", FootprintReport)
    research = load_json(journey, "research.json", ResearchReport)
    return ({f"F{x.number}" for x in footprints.items}, {f"R{x.number}" for x in research.items})


def _validate_research(raw: dict, fetched: list[str]) -> tuple[ResearchReport, list[dict]]:
    reasons = []
    kept = []
    for item in raw.get("items", []):
        if not isinstance(item, dict):
            reasons.append({"item": item, "reason": "잘못된 항목"})
        elif item.get("url") not in fetched:
            reasons.append({"item": item, "reason": "실제로 연 URL 아님"})
        elif not str(item.get("quote", "")).strip():
            reasons.append({"item": item, "reason": "인용문 없음"})
        else:
            try:
                from .schemas import ResearchItem
                kept.append(ResearchItem.from_dict(item))
            except (TypeError, ValueError, KeyError):
                reasons.append({"item": item, "reason": "형식 오류"})
    failures = [x for x in raw.get("failure_cases", []) if isinstance(x, str) and x.strip()]
    return ResearchReport(kept, failures or ["못 찾음"], len(kept)), reasons


def _validate_plan(raw: dict, allowed: set[str], version: int) -> tuple[Plan, list[dict]]:
    reasons = []
    weeks = []
    from .schemas import PlanWeek
    for week in raw.get("weeks", []):
        items = []
        for item in week.get("items", []):
            refs = item.get("evidence_refs", [])
            if not refs or any(ref not in allowed for ref in refs):
                reasons.append({"item": item, "reason": "존재하지 않는 근거 번호"})
                continue
            try:
                items.append(PlanItem.from_dict(item))
            except (TypeError, ValueError, KeyError):
                reasons.append({"item": item, "reason": "형식 오류"})
        weeks.append(PlanWeek(int(week["week"]), items))
    return Plan(version, str(raw.get("goal", "")), weeks), reasons


def _validate_pens(raw: dict, reviewer: str, allowed: set[str], targets: set[str]) -> tuple[RedPenReport, list[dict]]:
    reasons = []
    kept = []
    from .schemas import RedPen
    for index, item in enumerate(raw.get("items", [])):
        if index >= 3:
            reason = "검토자당 3개 초과"
        elif item.get("reviewer") != reviewer or item.get("target_item_id") not in targets:
            reason = "검토자 또는 대상 항목 오류"
        elif item.get("id") in {pen.id for pen in kept}:
            reason = "중복 빨간펜 번호"
        elif not item.get("evidence_refs") or any(ref not in allowed for ref in item["evidence_refs"]):
            reason = "존재하지 않는 근거 번호"
        else:
            try:
                kept.append(RedPen.from_dict(item))
                continue
            except (TypeError, ValueError, KeyError):
                reason = "형식 오류"
        reasons.append({"item": item, "reason": reason})
    return RedPenReport(kept), reasons


@register_stage("footprint")
def footprint(journey: str, progress: Progress = lambda _: None) -> None:
    progress("발자국 읽는 중")
    if not (journey_dir(journey) / "record.json").exists():
        raise FileNotFoundError("record.json")
    raw, _ = _invoke(journey, "footprint", ["record.json"], FootprintReport.json_schema(), mock_data.FOOTPRINT)
    save_json(journey, "footprint.json", FootprintReport.from_dict(raw))


@register_stage("research")
def research(journey: str, progress: Progress = lambda _: None) -> None:
    progress("승인 질문 조사 중")
    approved = load_json(journey, "approved_questions.json")
    if not isinstance(approved, list) or not approved or any(not isinstance(q, str) or not q.strip() for q in approved):
        raise ValueError("사람이 승인한 질문 목록이 필요합니다")
    raw, urls = _invoke(journey, "research", [], ResearchReport.json_schema(), mock_data.RESEARCH,
                        web=True, user="\n".join(approved))
    report, discarded = _validate_research(raw, urls)
    save_json(journey, "research.json", report)
    _discard(journey, "research", discarded)


@register_stage("plan")
def plan(journey: str, progress: Progress = lambda _: None) -> None:
    f_ids, r_ids = _report_ids(journey)
    progress("계획 v1 작성 중")
    raw, _ = _invoke(journey, "guide_v1", ["footprint.json", "research.json"], Plan.json_schema(), mock_data.V1)
    v1, discarded = _validate_plan(raw, f_ids | r_ids, 1)
    save_json(journey, "plan_v1.json", v1)
    _discard(journey, "plan_v1", discarded)
    targets = {item.id for week in v1.weeks for item in week.items}
    progress("독립 검토 중")
    practical_raw, _ = _invoke(journey, "practical", ["footprint.json", "plan_v1.json"], RedPenReport.json_schema(), mock_data.PENS_P)
    experience_raw, _ = _invoke(journey, "experience", ["research.json", "plan_v1.json"], RedPenReport.json_schema(), mock_data.PENS_E)
    practical, p_discard = _validate_pens(practical_raw, "현실 검토자", f_ids, targets)
    experience, e_discard = _validate_pens(experience_raw, "경험 검토자", r_ids, targets)
    save_json(journey, "red_pen_practical.json", practical)
    save_json(journey, "red_pen_experience.json", experience)
    _discard(journey, "red_pen_practical", p_discard)
    _discard(journey, "red_pen_experience", e_discard)
    progress("계획 v2 작성 중")
    raw, _ = _invoke(journey, "guide_v2", ["plan_v1.json", "red_pen_practical.json", "red_pen_experience.json"], Plan.json_schema(), mock_data.V2)
    v2, discarded = _validate_plan(raw, f_ids | r_ids, 2)
    valid_pens = {x.id for x in practical.items + experience.items}
    for week in v2.weeks:
        for item in week.items:
            original = item.applied_red_pens or []
            item.applied_red_pens = [pen for pen in original if pen in valid_pens]
            discarded.extend({"item": item.id, "reason": "존재하지 않는 빨간펜", "reference": pen}
                             for pen in original if pen not in valid_pens)
    save_json(journey, "plan_v2.json", v2)
    _discard(journey, "plan_v2", discarded)


def _write_exercises(journey: str, sheet: TaskSheet, files: list[dict]) -> None:
    root = journey_dir(journey) / "exercises"
    root.mkdir(parents=True, exist_ok=True)
    supplied = {x.get("name"): x.get("content") for x in files if isinstance(x, dict)}
    for task in sheet.tasks:
        if task.criterion_type != "test":
            continue
        for name in (task.practice_file, task.test_file):
            if not name or Path(name).name != name or not name.endswith(".py"):
                raise ValueError("Invalid exercise filename")
            content = supplied.get(name)
            if not isinstance(content, str):
                raise ValueError(f"Missing exercise code: {name}")
            (root / name).write_text(content, encoding="utf-8")


def _task_fallback(week: int) -> dict:
    if week == 1:
        sheet = mock_data.TASKS
        files = [{"name": name, "content": content}
                 for task in sheet["tasks"] for name, content in zip(
                     (task["practice_file"], task["test_file"]), mock_data.EXERCISES[task["id"]])]
    else:
        sheet = {"week": week, "tasks": [{"id": "t4", "week": week, "day": "일요일", "work": "MNIST 실행 결과 세 줄 정리", "criterion_type": "text", "criterion_value": 3}]}
        files = []
    return {"sheet": sheet, "files": files}


def _author_tasks(journey: str, week: int, previous: str | None = None) -> None:
    files = ["confirmed_plan.json"] + ([previous] if previous else [])
    fallback = _task_fallback(week)
    schema = {"type": "object", "properties": {"sheet": TaskSheet.json_schema(),
              "files": {"type": "array", "items": {"type": "object", "properties": {
                  "name": {"type": "string"}, "content": {"type": "string"}},
                  "required": ["name", "content"]}}}, "required": ["sheet", "files"]}
    raw, _ = _invoke(journey, "task_author", files, schema, fallback,
                     user=f"{week}주차 과제. 지난주 결과의 사실만 반영하라.")
    sheet = TaskSheet.from_dict(raw["sheet"])
    if sheet.week != week or any(task.week != week for task in sheet.tasks):
        raise ValueError("Task week mismatch")
    _write_exercises(journey, sheet, raw["files"])
    save_json(journey, f"tasks_week{week}.json", sheet)


@register_stage("tasks")
def tasks(journey: str, progress: Progress = lambda _: None) -> None:
    progress("이번 주 과제 출제 중")
    load_json(journey, "confirmed_plan.json", Plan)
    _author_tasks(journey, 1)


def _week_facts(journey: str, week: int) -> dict:
    sheet = load_json(journey, f"tasks_week{week}.json", TaskSheet)
    raw = load_json(journey, f"results_week{week}.json")
    results = [TaskResult.from_dict(x) for x in raw]
    by_id = {x.task_id: x for x in results}
    incomplete = [task.id for task in sheet.tasks if not by_id.get(task.id) or not by_id[task.id].completed]
    failed_tests = [task.id for task in sheet.tasks if task.criterion_type == "test" and task.id in incomplete]
    checks_path = journey_dir(journey) / "conditions.json"
    checks = json.loads(checks_path.read_text(encoding="utf-8")) if checks_path.exists() else []
    from collections import Counter
    from datetime import date
    broken = Counter()
    for check in checks:
        if check.get("mood") in {"😫", "😞", "힘듦", "bad"}:
            try:
                broken[date.fromisoformat(check["date"]).strftime("%A")] += 1
            except (KeyError, ValueError):
                pass
    return {"incomplete_task_ids": incomplete, "failed_test_ids": failed_tests,
            "frequently_broken_days": [day for day, count in broken.items() if count >= 2],
            "completed_count": sum(x.completed for x in results),
            "passed_test_count": sum(task.criterion_type == "test" and by_id.get(task.id) is not None
                                     and by_id[task.id].completed for task in sheet.tasks)}


@register_stage("weekly")
def weekly(journey: str, progress: Progress = lambda _: None) -> None:
    progress("과제 결과 계산 및 다음 주 조정 중")
    facts = _week_facts(journey, 1)
    save_json(journey, "week1_facts.json", facts)
    results = [TaskResult.from_dict(x) for x in load_json(journey, "results_week1.json")]
    notes = [f"못 한 과제: {', '.join(facts['incomplete_task_ids']) or '없음'}",
             f"실패 테스트: {', '.join(facts['failed_test_ids']) or '없음'}",
             f"자주 깨진 요일: {', '.join(facts['frequently_broken_days']) or '없음'}"]
    save_json(journey, "week1_summary.json", WeekSummary(1, results, facts["completed_count"], facts["passed_test_count"], notes))
    # This file is an explicit, code-derived input for the task author.
    _author_tasks(journey, 2, "week1_facts.json")


@register_stage("wrapup")
def wrapup(journey: str, progress: Progress = lambda _: None) -> None:
    progress("2주 결산 중")
    one = load_json(journey, "week1_summary.json", WeekSummary)
    two = _week_facts(journey, 2)
    total_tasks = len(load_json(journey, "tasks_week1.json", TaskSheet).tasks) + len(load_json(journey, "tasks_week2.json", TaskSheet).tasks)
    completed = one.completed_count + two["completed_count"]
    marker = "●" if completed == total_tasks else "◐" if completed else "✕"
    confirmed = load_json(journey, "confirmed_plan.json", Plan)
    entry = PathEntry("1–2주", confirmed.goal, marker, completed, one.passed_test_count + two["passed_test_count"])
    save_json(journey, "path_entry.json", entry)
    history_path = journey_dir(journey) / "path_history.json"
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
    history.append(entry.to_dict())
    save_json(journey, "path_history.json", history)
    save_json(journey, "next_two_weeks.json", {"source": "1–2주 결과", "goal": confirmed.goal,
              "week1_facts": load_json(journey, "week1_facts.json"), "week2_facts": two,
              "next_step": "미완료 과제를 먼저 재시도하고 MNIST를 확장"})
    from .schemas import PlanWeek
    refs = next((item.evidence_refs for week in confirmed.weeks for item in week.items if item.evidence_refs), [])
    missed = load_json(journey, "week1_facts.json")["incomplete_task_ids"] + two["incomplete_task_ids"]
    retry = f"미완료 과제 {', '.join(missed)} 다시 시도" if missed else "MNIST 실행 과정을 다시 정리"
    next_plan = Plan(1, confirmed.goal + " 다음 2주", [
        PlanWeek(3, [PlanItem("next3", retry, refs)]),
        PlanWeek(4, [PlanItem("next4", "MNIST 예제를 변형해 결과 기록", refs)])])
    save_json(journey, "next_plan.json", next_plan)


@register_stage("baseline")
def baseline(journey: str, progress: Progress = lambda _: None) -> None:
    progress("단일 에이전트 기준선 작성 중")
    files = ["record.json", "footprint.json", "research.json"]
    schema = {"type": "object", "properties": {"initial_plan": Plan.json_schema(),
              "self_review": {"type": "array", "items": {"type": "string"}},
              "revised_plan": Plan.json_schema()},
              "required": ["initial_plan", "self_review", "revised_plan"]}
    raw, _ = _invoke(journey, "baseline", files, schema, mock_data.BASELINE,
                     user="계획을 짜고 스스로 문제점을 찾아 고쳐라.")
    f_ids, r_ids = _report_ids(journey)
    first, first_discarded = _validate_plan(raw["initial_plan"], f_ids | r_ids, 1)
    revised, revised_discarded = _validate_plan(raw["revised_plan"], f_ids | r_ids, 2)
    save_json(journey, "baseline.json", {"initial_plan": first.to_dict(),
              "self_review": [x for x in raw["self_review"] if isinstance(x, str) and x.strip()],
              "revised_plan": revised.to_dict()})
    discarded = first_discarded + revised_discarded
    _discard(journey, "baseline", discarded)


def fill_demo_results(journey: str, week: int, *, passed: bool = True) -> None:
    """Test mode: inject synthetic condition and task observations, then run stages."""
    sheet = load_json(journey, f"tasks_week{week}.json", TaskSheet)
    results = [TaskResult(task.id, passed, "1/1" if task.criterion_type == "test" else 3,
                          f"2026-11-{13 + week:02d}T00:00:00+00:00", "1 passed" if passed and task.criterion_type == "test" else None)
               for task in sheet.tasks]
    save_json(journey, f"results_week{week}.json", [x.to_dict() for x in results])
    save_json(journey, "conditions.json", [{"date": "2026-11-16", "mood": "😫"},
                                            {"date": "2026-11-23", "mood": "😫"}])


def run_demo_weeks(journey: str) -> None:
    fill_demo_results(journey, 1)
    weekly(journey)
    fill_demo_results(journey, 2)
    wrapup(journey)
