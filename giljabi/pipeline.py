"""Isolated stages and deterministic post checks for a two week journey."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from . import mock_data, prompts
from .conditions import NEGATIVE_MOODS, WEEKDAYS_KO
from .engine import CodexAgent, agent_engine, make_llm
from .isolation import prepare_run
from .jobs import register_stage
from .schemas import (ADJUSTMENT_STRATEGIES, Adjustment, FootprintReport, Plan, PlanItem,
                      RedPenReport, ResearchReport, TaskSheet, TaskResult, WeekSummary, PathEntry)
from .store import journey_dir, load_json, save_json

Progress = Callable[[str], None]
READ_WRITE = ["Read", "Write"]
WEB_WRITE = ["WebSearch", "WebFetch", "Write"]
_SAFE_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
FILE_MEANINGS = {
    "record.json": "처음 질문 답과 목표를 담은 내 기록",
    "footprint.json": "발자국보고서; 항목 번호 F1, F2처럼 인용",
    "research.json": "조사보고서; 항목 번호 R1, R2처럼 인용",
    "plan_v1.json": "길잡이의 2주 계획 초안 v1",
    "red_pen_practical.json": "현실 검토자의 빨간펜 P 번호",
    "red_pen_experience.json": "경험 검토자의 빨간펜 E 번호",
    "confirmed_plan.json": "사람이 확정한 2주 계획",
    "conditions.json": "날짜별 컨디션 기록",
    "path_history.json": "이전 2주 길의 결산 기록",
    "diary.json": "선택 일기",
    "diary.md": "선택 일기",
    "next_two_weeks.json": "2주 결산의 코드 계산 사실",
}


def _file_meaning(name: str) -> str:
    if name in FILE_MEANINGS:
        return FILE_MEANINGS[name]
    if name.startswith("footprint_c") and name.endswith(".json"):
        return "해당 사이클의 발자국보고서; F 번호는 이 파일에서만 해석"
    if name.startswith("research_c") and name.endswith(".json"):
        return "해당 사이클의 조사보고서; R 번호는 이 파일에서만 해석"
    if name.startswith("results_week"):
        return "해당 주차 과제 제출과 채점 결과"
    if name.startswith("tasks_week"):
        return "해당 주차에 낸 과제의 요일·완료 기준"
    if name.startswith("week") and name.endswith("_facts.json"):
        return "해당 주차 결과를 코드로 계산한 사실"
    return "이 단계에 필요한 기록"


def _engine(journey: str, agent: str) -> str:
    path = journey_dir(journey) / "settings.json"
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return agent_engine(settings, agent)


def _invoke(journey: str, agent: str, files: list[str], schema: dict, fallback: dict,
            *, web: bool = False, user: str = "", private_fields: tuple[str, ...] = ()) -> tuple[dict, list[str]]:
    mode = _engine(journey, agent)
    tools = CodexAgent.tools if mode == "codex" else WEB_WRITE if web else READ_WRITE
    # Codex's sandbox can read outside the workspace, so the manifest must not claim restriction.
    workspace = prepare_run(journey, agent, files, tools, web, mode, restricted=mode != "codex")
    if web and files:
        raise ValueError("Web researcher must receive no files")
    instruction = prompts.COMMON + "\n" + prompts.PROMPTS[agent]
    inputs = "\n".join(f"- {name}: {_file_meaning(name)}" for name in files)
    request = user if web else f"받은 파일 (Read로 정확한 경로를 열 것):\n{inputs}\n최종 structured_output JSON으로 답하라. {user}"
    result = make_llm(mode).json(instruction, request, schema, fallback, workspace,
                                 tools=tools, restricted=True, web=web)
    if result.error:
        raise RuntimeError(f"{agent}: {result.error}")
    public_output = {key: value for key, value in result.output.items() if key not in private_fields}
    (workspace / "output.json").write_text(json.dumps(public_output, ensure_ascii=False, indent=2), encoding="utf-8")
    save_json(journey, f"audit/{agent}-{workspace.parent.name}.json", {
        "agent": agent, "run": workspace.parent.name, "error": result.error,
        "fetched_urls": result.fetched_urls, "searched_queries": result.searched_queries})
    return result.output, (mock_data.URLS if web and mode == "mock" else result.fetched_urls)


def _discard(journey: str, stage: str, reasons: list[dict]) -> None:
    save_json(journey, f"validation/{stage}.json", {"discarded_count": len(reasons), "discarded": reasons})


def _sources(cycle: int) -> dict[str, str]:
    if cycle < 1:
        raise ValueError("Cycle must be positive")
    return {"footprint": f"footprint_c{cycle}.json", "research": f"research_c{cycle}.json"}


def _report_ids(journey: str, cycle: int = 1) -> tuple[set[str], set[str]]:
    sources = _sources(cycle)
    root = journey_dir(journey)
    footprint_file = sources["footprint"] if cycle > 1 or (root / sources["footprint"]).is_file() else "footprint.json"
    research_file = sources["research"] if cycle > 1 or (root / sources["research"]).is_file() else "research.json"
    footprints = load_json(journey, footprint_file, FootprintReport)
    research = load_json(journey, research_file, ResearchReport)
    return ({f"F{x.number}" for x in footprints.items}, {f"R{x.number}" for x in research.items})


def resolve_evidence(journey: str, document: Plan | RedPenReport, reference: str) -> dict:
    """Resolve a plan or review's F/R number through its frozen report path."""
    source_key, contract = ("footprint", FootprintReport) if reference.startswith("F") else ("research", ResearchReport)
    sources = document.source_reports or _sources(1)
    path = sources[source_key]
    if not document.source_reports and not (journey_dir(journey) / path).is_file():
        path = f"{source_key}.json"
    report = load_json(journey, path, contract)
    for item in report.items:
        if f"{reference[0]}{item.number}" == reference:
            return item.to_dict()
    raise KeyError(reference)


def resolve_plan_evidence(journey: str, plan: Plan, reference: str) -> dict:
    """Backward compatible plan evidence helper."""
    return resolve_evidence(journey, plan, reference)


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
    from .schemas import FailureCase
    valid_refs = {f"R{item.number}" for item in kept}
    failures = []
    for item in raw.get("failure_cases", []):
        if (not isinstance(item, dict) or not str(item.get("content", "")).strip()
                or not item.get("evidence_refs")
                or any(ref not in valid_refs for ref in item["evidence_refs"])):
            reasons.append({"item": item, "reason": "실패 사례 근거 없음"})
            continue
        try:
            failures.append(FailureCase.from_dict(item))
        except (TypeError, ValueError, KeyError):
            reasons.append({"item": item, "reason": "실패 사례 형식 오류"})
    return ResearchReport(kept, failures or [FailureCase("못 찾음", [])], len(kept)), reasons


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
def footprint(journey: str, progress: Progress = lambda _: None, *, cycle: int = 1) -> None:
    progress("발자국 읽는 중")
    if not (journey_dir(journey) / "record.json").exists():
        raise FileNotFoundError("record.json")
    root = journey_dir(journey)
    if cycle == 1 and (root / "plan_v1.json").is_file() and (root / "footprint_c1.json").is_file():
        raise RuntimeError("1주기 계획이 참조한 발자국보고서는 덮어쓸 수 없습니다")
    if cycle == 2 and (root / "next_plan.json").is_file():
        raise RuntimeError("2주기 초안이 참조한 발자국보고서는 덮어쓸 수 없습니다")
    optional = ["conditions.json", "diary.json", "diary.md", "path_history.json", "next_two_weeks.json"]
    optional += sorted(path.name for path in root.glob("results_week*.json"))
    optional += sorted(path.name for path in root.glob("week*_facts.json"))
    files = ["record.json"] + [name for name in optional if (root / name).is_file()]
    fallback = json.loads(json.dumps(mock_data.FOOTPRINT, ensure_ascii=False))
    if (root / "next_two_weeks.json").is_file():
        facts = load_json(journey, "next_two_weeks.json")
        dates = [result["checked_at"][:10] for week in (1, 2)
                 for result in load_json(journey, f"results_week{week}.json")]
        fallback["items"].append({"number": 3,
            "content": f"지난 2주 완료 과제 {facts['completed_tasks']}개, 통과 테스트 {facts['passed_tests']}개",
            "evidence_dates": sorted(set(dates))})
    raw, _ = _invoke(journey, "footprint", files, FootprintReport.json_schema(), fallback)
    report = FootprintReport.from_dict(raw)
    save_json(journey, _sources(cycle)["footprint"], report)
    if cycle == 1:
        save_json(journey, "footprint.json", report)


@register_stage("research")
def research(journey: str, progress: Progress = lambda _: None, *, cycle: int = 1) -> None:
    progress("승인 질문 조사 중")
    root = journey_dir(journey)
    if cycle == 1 and (root / "plan_v1.json").is_file() and (root / "research_c1.json").is_file():
        raise RuntimeError("1주기 계획이 참조한 조사보고서는 덮어쓸 수 없습니다")
    if cycle == 2 and (root / "next_plan.json").is_file():
        raise RuntimeError("2주기 초안이 참조한 조사보고서는 덮어쓸 수 없습니다")
    approved = load_json(journey, "approved_questions.json")
    if not isinstance(approved, list) or not approved or any(not isinstance(q, str) or not q.strip() for q in approved):
        raise ValueError("사람이 승인한 질문 목록이 필요합니다")
    raw, urls = _invoke(journey, "research", [], ResearchReport.json_schema(), mock_data.RESEARCH,
                        web=True, user="\n".join(approved))
    report, discarded = _validate_research(raw, urls)
    save_json(journey, _sources(cycle)["research"], report)
    if cycle == 1:
        save_json(journey, "research.json", report)
    _discard(journey, "research", discarded)


@register_stage("plan")
def plan(journey: str, progress: Progress = lambda _: None) -> None:
    f_ids, r_ids = _report_ids(journey)
    progress("계획 v1 작성 중")
    raw, _ = _invoke(journey, "guide_v1", ["footprint.json", "research.json"], Plan.json_schema(), mock_data.V1)
    v1, discarded = _validate_plan(raw, f_ids | r_ids, 1)
    v1.source_reports = _sources(1)
    save_json(journey, "plan_v1.json", v1)
    _discard(journey, "plan_v1", discarded)
    targets = {item.id for week in v1.weeks for item in week.items}
    progress("독립 검토 중")
    practical_raw, _ = _invoke(journey, "practical", ["footprint.json", "plan_v1.json"], RedPenReport.json_schema(), mock_data.PENS_P)
    experience_raw, _ = _invoke(journey, "experience", ["research.json", "plan_v1.json"], RedPenReport.json_schema(), mock_data.PENS_E)
    practical, p_discard = _validate_pens(practical_raw, "현실 검토자", f_ids, targets)
    experience, e_discard = _validate_pens(experience_raw, "경험 검토자", r_ids, targets)
    practical.source_reports = {"footprint": _sources(1)["footprint"]}
    experience.source_reports = {"research": _sources(1)["research"]}
    save_json(journey, "red_pen_practical.json", practical)
    save_json(journey, "red_pen_experience.json", experience)
    _discard(journey, "red_pen_practical", p_discard)
    _discard(journey, "red_pen_experience", e_discard)
    progress("계획 v2 작성 중")
    raw, _ = _invoke(journey, "guide_v2", ["plan_v1.json", "red_pen_practical.json", "red_pen_experience.json"], Plan.json_schema(), mock_data.V2)
    v2, discarded = _validate_plan(raw, f_ids | r_ids, 2)
    v2.source_reports = _sources(1)
    valid_pens = {x.id for x in practical.items + experience.items}
    for week in v2.weeks:
        for item in week.items:
            original = item.applied_red_pens or []
            item.applied_red_pens = [pen for pen in original if pen in valid_pens]
            discarded.extend({"item": item.id, "reason": "존재하지 않는 빨간펜", "reference": pen}
                             for pen in original if pen not in valid_pens)
    save_json(journey, "plan_v2.json", v2)
    _discard(journey, "plan_v2", discarded)


def _python_filename(name: str | None) -> bool:
    if not isinstance(name, str) or Path(name).name != name or not name.endswith(".py"):
        return False
    stem = Path(name).stem
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}
    return stem.isidentifier() and stem.upper() not in reserved


def _check_exercise(task, supplied: dict, solutions: dict) -> str | None:
    """Return a reason if the test cannot distinguish blank from reference answer."""
    if not (_python_filename(task.practice_file) and _python_filename(task.test_file)):
        return "잘못된 연습/테스트 파일 이름"
    if task.practice_file == task.test_file:
        return "연습파일과 테스트 파일 이름이 같음"
    practice = supplied.get(task.practice_file)
    test = supplied.get(task.test_file)
    solution = solutions.get(task.id)
    if any(not isinstance(code, str) or not code.strip() for code in (practice, test, solution)):
        return "연습파일·테스트·참고 정답 중 누락"
    import tempfile
    from .grading import grade
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / task.practice_file).write_text(practice, encoding="utf-8")
        (root / task.test_file).write_text(test, encoding="utf-8")
        answer = root / "reference_answer.py"
        answer.write_text(solution, encoding="utf-8")
        blank_result = grade(task, root / task.practice_file, root)
        answer_result = grade(task, answer, root)
        if blank_result.completed:
            return "빈칸 연습파일에서도 테스트 통과"
        if not answer_result.completed:
            return "참고 정답에서도 테스트 실패"
    return None


def _validate_and_save_exercises(journey: str, week: int, sheet: TaskSheet, raw: dict) -> list[dict]:
    supplied = {x.get("name"): x.get("content") for x in raw.get("files", []) if isinstance(x, dict)}
    solutions = {x.get("task_id"): x.get("content") for x in raw.get("solutions", []) if isinstance(x, dict)}
    problems = []
    used = set()
    checked = []
    for task in sheet.tasks:
        if task.criterion_type != "test":
            continue
        if task.practice_file in used or task.test_file in used:
            reason = "다른 과제와 파일 이름 중복"
        else:
            reason = _check_exercise(task, supplied, solutions)
        if reason:
            problems.append({"task_id": task.id, "reason": reason})
        else:
            checked.append(task)
            used.update((task.practice_file, task.test_file))
    if problems:
        return problems
    if not checked:
        return []
    root = journey_dir(journey) / "exercises" / f"week{week}"
    private = journey_dir(journey) / "private" / "solutions" / f"week{week}"
    root.mkdir(parents=True, exist_ok=True)
    private.mkdir(parents=True, exist_ok=True)
    for index, task in enumerate(checked, 1):
        (root / task.practice_file).write_text(supplied[task.practice_file], encoding="utf-8")
        (root / task.test_file).write_text(supplied[task.test_file], encoding="utf-8")
        (private / f"solution_{index:02d}.py").write_text(solutions[task.id], encoding="utf-8")
    return []


def _task_fallback(week: int) -> dict:
    if week == 1:
        sheet = mock_data.TASKS
        files = [{"name": name, "content": content}
                 for task in sheet["tasks"] for name, content in zip(
                     (task["practice_file"], task["test_file"]), mock_data.EXERCISES[task["id"]])]
    else:
        sheet = {"week": week, "tasks": [{"id": "t4", "week": week, "day": "일요일", "work": "MNIST 실행 결과 세 줄 정리", "criterion_type": "text", "criterion_value": 3}],
                 "adjustments": [{"task_id": "t4", "strategy": "분량 줄이기", "based_on": "월요일",
                                  "reason": "월요일 컨디션이 두 번 나빠 월요일 과제를 빼고 일요일 세 줄 정리 하나로 줄였다."}]}
        files = []
    solutions = [{"task_id": task["id"], "content": mock_data.ANSWER[task["id"]]}
                 for task in sheet["tasks"] if task["criterion_type"] == "test"]
    return {"sheet": sheet, "files": files, "solutions": solutions}


def _normalize_task_ids(raw: dict) -> dict:
    """Replace unsafe or duplicate model IDs before they reach file paths or UI keys."""
    result = deepcopy(raw)
    used: set[str] = set()
    remapped: dict[str, str] = {}
    for index, item in enumerate(result["sheet"]["tasks"], 1):
        old = item.get("id")
        if not isinstance(old, str) or not _SAFE_TASK_ID.fullmatch(old) or old in used:
            candidate = f"task_{index}"
            serial = 1
            while candidate in used:
                candidate = f"task_{index}_{serial}"
                serial += 1
            if not _SAFE_TASK_ID.fullmatch(candidate):
                raise ValueError("Too many tasks to assign a safe ID")
            item["id"] = candidate
            if isinstance(old, str) and old not in remapped and old not in used:
                remapped[old] = candidate
        used.add(item["id"])
    for solution in result.get("solutions", []):
        if isinstance(solution, dict) and solution.get("task_id") in remapped:
            solution["task_id"] = remapped[solution["task_id"]]
    for adjustment in result["sheet"].get("adjustments") or []:
        if isinstance(adjustment, dict) and adjustment.get("task_id") in remapped:
            adjustment["task_id"] = remapped[adjustment["task_id"]]
    return result


def _validate_adjustments(raw: Any, task_ids: set[str], facts: dict | None) -> tuple[list[Adjustment], list[dict]]:
    """Keep only adjustments whose `based_on` is a fact the code computed from last week."""
    if not facts:
        return [], [{"adjustment": item, "reason": "지난주 사실이 없는 주의 조정"} for item in raw or []]
    allowed = {"재도전": set(facts.get("incomplete_task_ids", [])),
               "당기기": set(facts.get("not_submitted_ids", [])),
               "분량 줄이기": set(facts.get("frequently_broken_days", []))}
    kept: list[Adjustment] = []
    reasons: list[dict] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("strategy") not in ADJUSTMENT_STRATEGIES:
            reason = "알 수 없는 조정 전략"
        elif item.get("task_id") not in task_ids:
            reason = "이번 주에 없는 과제"
        elif item.get("based_on") not in allowed[item["strategy"]]:
            reason = "지난주 사실에 없는 근거"
        elif not isinstance(item.get("reason"), str) or not item["reason"].strip():
            reason = "조정 이유 없음"
        else:
            kept.append(Adjustment.from_dict(item))
            continue
        reasons.append({"adjustment": item, "reason": reason})
    return kept, reasons


def _author_tasks(journey: str, week: int, previous: str | None = None) -> None:
    files = ["confirmed_plan.json"]
    if previous:
        files += [f"tasks_week{week - 1}.json", f"results_week{week - 1}.json", previous]
    fallback = _task_fallback(week)
    code_item = {"type": "object", "properties": {
        "name": {"type": "string"}, "content": {"type": "string"}}, "required": ["name", "content"]}
    solution_item = {"type": "object", "properties": {
        "task_id": {"type": "string"}, "content": {"type": "string"}}, "required": ["task_id", "content"]}
    schema = {"type": "object", "properties": {"sheet": TaskSheet.json_schema(),
              "files": {"type": "array", "items": code_item},
              "solutions": {"type": "array", "items": solution_item}},
              "required": ["sheet", "files", "solutions"]}
    facts = load_json(journey, previous) if previous else None
    history = []
    for attempt in (1, 2):
        raw, _ = _invoke(journey, "task_author", files, schema, fallback,
                         user=f"{week}주차 과제. 지난주 결과의 사실만 반영하라. 재출제 시도 {attempt}/2.",
                         private_fields=("solutions",))
        raw = _normalize_task_ids(raw)
        raw_adjustments = raw["sheet"].pop("adjustments", None) or []
        sheet = TaskSheet.from_dict(raw["sheet"])
        if sheet.week != week or any(task.week != week for task in sheet.tasks):
            raise ValueError("Task week mismatch")
        problems = _validate_and_save_exercises(journey, week, sheet, raw)
        history.extend({**item, "attempt": attempt} for item in problems)
        if not problems:
            break
    if problems:
        bad_ids = {item["task_id"] for item in problems}
        from dataclasses import replace
        sheet.tasks = [replace(task, criterion_type="text", criterion_value=3,
                               practice_file=None, test_file=None,
                               work=task.work + " (세 줄 정리)") if task.id in bad_ids else task
                       for task in sheet.tasks]
        # Valid tasks from the second attempt are still published.
        clean = {"files": raw.get("files", []), "solutions": raw.get("solutions", [])}
        valid_sheet = TaskSheet(week, [task for task in TaskSheet.from_dict(raw["sheet"]).tasks
                                      if task.id not in bad_ids])
        _validate_and_save_exercises(journey, week, valid_sheet, clean)
    sheet.adjustments, dropped = _validate_adjustments(raw_adjustments, {task.id for task in sheet.tasks}, facts)
    history.extend(dropped)
    _discard(journey, f"tasks_week{week}", history)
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
    not_submitted = [task.id for task in sheet.tasks if task.id not in by_id or
                     by_id[task.id].test_log == "제출 파일 없음"]
    failed_tests = [task.id for task in sheet.tasks if task.criterion_type == "test"
                    and task.id in by_id and task.id not in not_submitted and not by_id[task.id].completed]
    checks_path = journey_dir(journey) / "conditions.json"
    checks = json.loads(checks_path.read_text(encoding="utf-8")) if checks_path.exists() else []
    from collections import Counter
    from datetime import date
    broken = Counter(task.day for task in sheet.tasks if task.id in incomplete)
    incomplete_by_day = dict(broken)
    bad_conditions = Counter()
    for check in checks:
        if check.get("mood") in NEGATIVE_MOODS:
            try:
                day = WEEKDAYS_KO[date.fromisoformat(check["date"]).weekday()]
                bad_conditions[day] += 1
                broken[day] += 1
            except (KeyError, ValueError):
                pass
    return {"incomplete_task_ids": incomplete, "not_submitted_ids": not_submitted,
            "failed_test_ids": failed_tests, "incomplete_by_day": incomplete_by_day,
            "bad_condition_by_day": dict(bad_conditions),
            "frequently_broken_days": [day for day, count in broken.items() if count >= 2],
            "completed_count": sum(bool(by_id.get(task.id) and by_id[task.id].completed) for task in sheet.tasks),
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
    history = [old for old in history if old.get("period") != entry.period]
    history.append(entry.to_dict())
    save_json(journey, "path_history.json", history)
    save_json(journey, "next_two_weeks.json", {"source": "1–2주 결과", "goal": confirmed.goal,
              "week1_facts": load_json(journey, "week1_facts.json"), "week2_facts": two,
              "completed_tasks": completed, "passed_tests": entry.passed_tests})
    root = journey_dir(journey)
    # Keep old journeys readable while ensuring each plan uses an immutable report snapshot.
    for kind, contract in (("footprint", FootprintReport), ("research", ResearchReport)):
        first = _sources(1)[kind]
        if not (root / first).is_file():
            save_json(journey, first, load_json(journey, f"{kind}.json", contract))
    if not (root / "next_plan.json").is_file():
        # No new web question has been approved, so the second cycle starts with a
        # frozen copy of the first cycle's research and a fresh private footprint.
        save_json(journey, _sources(2)["research"],
                  load_json(journey, _sources(1)["research"], ResearchReport))
        footprint(journey, progress, cycle=2)
        next_plan(journey, progress)


@register_stage("next_plan")
def next_plan(journey: str, progress: Progress = lambda _: None) -> None:
    progress("다음 2주 길잡이 초안 작성 중")
    sources = _sources(2)
    files = [sources["footprint"], sources["research"], "confirmed_plan.json", "next_two_weeks.json"]
    raw, _ = _invoke(journey, "guide_next", files, Plan.json_schema(), mock_data.NEXT_PLAN,
                     user="직전 2주 결과를 반영한 3·4주 계획 초안을 작성하라.")
    f_ids, r_ids = _report_ids(journey, cycle=2)
    result, discarded = _validate_plan(raw, f_ids | r_ids, 1)
    result.source_reports = sources
    _discard(journey, "next_plan", discarded)
    if not any(week.items for week in result.weeks):
        raise ValueError("다음 계획에 근거가 유효한 항목이 없습니다")
    save_json(journey, "next_plan.json", result)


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
    first.source_reports = _sources(1)
    revised.source_reports = _sources(1)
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


@register_stage("demo")
def demo(journey: str, progress: Progress = lambda _: None) -> None:
    progress("연습용 여정의 가짜 2주 결과 생성 중")
    run_demo_weeks(journey)
