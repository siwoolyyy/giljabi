import json
from pathlib import Path

import pytest

from giljabi import jobs, mock_data, pipeline, store
from giljabi.engine import AgentResult
from giljabi.grading import grade, grade_and_record
from giljabi.schemas import Plan, RedPenReport, Task, TaskSheet


@pytest.fixture
def journey(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    store.save_json("study", "record.json", {"goal": "PyTorch 기초 공부", "initial_answers": {
        "level": "파이썬 기초 O, 머신러닝 X", "weekday": "출근 전 30분",
        "weekend": "일요일 오후", "past_stop": "수학 때문에 2강에서 중단"}})
    return "study"


def _prepare(journey):
    pipeline.footprint(journey)
    store.save_json(journey, "approved_questions.json", mock_data.FOOTPRINT["anonymous_question_draft"])
    pipeline.research(journey)
    pipeline.plan(journey)


def test_mock_full_flow_and_saved_files(journey):
    assert {"footprint", "research", "plan", "tasks", "weekly", "wrapup", "next_plan", "baseline"} <= set(jobs.STAGES)
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.run_demo_weeks(journey)
    pipeline.baseline(journey)
    root = store.journey_dir(journey)
    for name in ["footprint.json", "research.json", "footprint_c1.json", "research_c1.json",
                 "footprint_c2.json", "research_c2.json", "plan_v1.json", "red_pen_practical.json",
                 "red_pen_experience.json", "plan_v2.json", "tasks_week1.json",
                 "tasks_week2.json", "week1_summary.json", "path_entry.json",
                 "next_two_weeks.json", "next_plan.json", "baseline.json"]:
        assert (root / name).is_file(), name
    assert len(store.load_json(journey, "red_pen_practical.json")["items"]) == 2
    assert len(store.load_json(journey, "red_pen_experience.json")["items"]) == 2
    assert len(store.load_json(journey, "tasks_week1.json")["tasks"]) == 3
    assert all((root / "exercises" / "week1" / f"exercise_0{i}.py").is_file() for i in range(1, 4))
    assert all((root / "private" / "solutions" / "week1" / f"solution_0{i}.py").is_file() for i in range(1, 4))
    assert not list((root / "exercises").rglob("solution_*.py"))
    assert store.load_json(journey, "path_entry.json")["marker"] == "●"
    assert [week["week"] for week in store.load_json(journey, "next_plan.json")["weeks"]] == [3, 4]
    assert store.load_json(journey, "plan_v2.json")["source_reports"] == {
        "footprint": "footprint_c1.json", "research": "research_c1.json"}
    assert store.load_json(journey, "next_plan.json")["source_reports"] == {
        "footprint": "footprint_c2.json", "research": "research_c2.json"}
    baseline = store.load_json(journey, "baseline.json")
    assert baseline["revised_plan"]["version"] == 2
    assert len(baseline["self_review"]) == 2
    assert all(not item.get("applied_red_pens") for week in baseline["revised_plan"]["weeks"] for item in week["items"])


def test_agent_manifests_match_spec(journey):
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.baseline(journey)
    manifests = {}
    for path in (store.journey_dir(journey) / "runs").rglob("*.manifest.json"):
        item = json.loads(path.read_text(encoding="utf-8"))
        manifests[item["agent"]] = (item, path.parent / path.stem.replace(".manifest", ""))
    expected = {
        "footprint": ["record.json"], "research": [],
        "guide_v1": ["footprint.json", "research.json"],
        "practical": ["footprint.json", "plan_v1.json"],
        "experience": ["research.json", "plan_v1.json"],
        "guide_v2": ["plan_v1.json", "red_pen_practical.json", "red_pen_experience.json"],
        "task_author": ["confirmed_plan.json"],
        "baseline": ["record.json", "footprint.json", "research.json"],
    }
    assert set(manifests) == set(expected)
    for agent, files in expected.items():
        manifest, _ = manifests[agent]
        assert manifest["files"] == files
        assert manifest["restricted"] is True
        assert manifest["tools"] == (["WebSearch", "WebFetch", "Write"] if agent == "research" else ["Read", "Write"])
    researcher = manifests["research"][0]
    assert researcher["web"] is True
    research_folder = next((store.journey_dir(journey) / "runs").rglob("research"))
    assert not (research_folder / "record.json").exists()
    assert not (research_folder / "footprint.json").exists()


def test_research_removes_unopened_url_and_missing_quote():
    raw = {"items": [mock_data.RESEARCH["items"][0],
                     {**mock_data.RESEARCH["items"][1], "url": "https://unopened.invalid"},
                     {**mock_data.RESEARCH["items"][2], "quote": ""}], "failure_cases": []}
    report, discarded = pipeline._validate_research(raw, [mock_data.URLS[0], mock_data.URLS[2]])
    assert [x.number for x in report.items] == [1]
    assert [x.content for x in report.failure_cases] == ["못 찾음"]
    assert [x["reason"] for x in discarded] == ["실제로 연 URL 아님", "인용문 없음"]


def test_red_pen_fourth_and_unknown_evidence_are_discarded():
    raw = {"items": [mock_data.PENS_P["items"][0],
                     {**mock_data.PENS_P["items"][1], "evidence_refs": ["F99"]},
                     {**mock_data.PENS_P["items"][1], "id": "P3"},
                     {**mock_data.PENS_P["items"][1], "id": "P4"}]}
    report, discarded = pipeline._validate_pens(raw, "현실 검토자", {"F1", "F2"}, {"w1a", "w2a"})
    assert [x.id for x in report.items] == ["P1", "P3"]
    assert [x["reason"] for x in discarded] == ["존재하지 않는 근거 번호", "검토자당 3개 초과"]
    plan, removed = pipeline._validate_plan({"goal": "x", "weeks": [{"week": 1, "items": [
        {"id": "bad", "content": "x", "evidence_refs": ["R99"]}]}]}, {"F1"}, 1)
    assert plan.weeks[0].items == [] and len(removed) == 1


def test_pytest_grading_answer_passes_blank_fails(journey, tmp_path):
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    task = store.load_json(journey, "tasks_week1.json", TaskSheet).tasks[0]
    root = store.journey_dir(journey) / "exercises" / "week1"
    blank = grade(task, root / task.practice_file, root)
    assert blank.completed is False and blank.observed_value == "0/1"
    answer = tmp_path / "answer.py"
    answer.write_text(mock_data.ANSWER[task.id], encoding="utf-8")
    passed = grade(task, answer, root)
    assert passed.completed is True and passed.observed_value == "1/1"
    assert "1 passed" in passed.test_log
    recorded = grade_and_record(journey, 1, task.id, answer)
    assert recorded.completed is True
    assert store.load_json(journey, "results_week1.json")[0]["test_log"] == recorded.test_log


def test_weekly_facts_are_computed_from_results(journey):
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.fill_demo_results(journey, 1, passed=False)
    facts = pipeline._week_facts(journey, 1)
    assert facts["incomplete_task_ids"] == ["t1", "t2", "t3"]
    assert facts["failed_test_ids"] == ["t1", "t2", "t3"]
    assert facts["frequently_broken_days"] == ["월요일"]
    assert facts["incomplete_by_day"] == {"월요일": 1, "수요일": 1, "금요일": 1}
    assert facts["bad_condition_by_day"] == {"월요일": 2}


def test_failure_cases_require_surviving_research_refs():
    raw = {"items": [mock_data.RESEARCH["items"][0]], "failure_cases": [
        {"content": "근거 없는 사례", "evidence_refs": ["R2"]},
        {"content": "근거 있는 사례", "evidence_refs": ["R1"]}]}
    report, discarded = pipeline._validate_research(raw, [mock_data.URLS[0]])
    assert [item.content for item in report.failure_cases] == ["근거 있는 사례"]
    assert discarded[0]["reason"] == "실패 사례 근거 없음"
    report, _ = pipeline._validate_research({"items": [], "failure_cases": raw["failure_cases"]}, [])
    assert [item.content for item in report.failure_cases] == ["못 찾음"]


def test_task_author_retries_then_demotes_fake_and_broken_tests(journey, monkeypatch):
    task = mock_data.TASKS["tasks"][0]
    two_cases = [("def test_fake():\n    assert True\n", "빈칸 연습파일에서도 테스트 통과"),
                 ("from exercise_01 import make_tensor\n\ndef test_wrong():\n    assert make_tensor() == 9\n", "참고 정답에서도 테스트 실패")]
    for test_code, expected_reason in two_cases:
        raw = {"sheet": {"week": 1, "tasks": [task]},
               "files": [{"name": task["practice_file"], "content": mock_data.EXERCISES["t1"][0]},
                         {"name": task["test_file"], "content": test_code}],
               "solutions": [{"task_id": "t1", "content": mock_data.ANSWER["t1"]}]}
        calls = []

        def fake_invoke(*args, **kwargs):
            calls.append(args[1])
            return raw, []

        monkeypatch.setattr(pipeline, "_invoke", fake_invoke)
        pipeline._author_tasks(journey, 1)
        result = store.load_json(journey, "tasks_week1.json", TaskSheet).tasks[0]
        assert result.criterion_type == "text"
        assert result.practice_file is None and result.test_file is None
        assert calls == ["task_author", "task_author"]
        validation = store.load_json(journey, "validation/tasks_week1.json")
        assert validation["discarded_count"] == 2
        assert all(row["reason"] == expected_reason for row in validation["discarded"])
        assert not (store.journey_dir(journey) / "exercises" / "week1" / task["test_file"]).exists()


def test_prompts_name_each_received_file_and_keep_web_question_only(journey, monkeypatch):
    captured = []

    class Spy:
        def json(self, system, user, schema, fallback, workspace, **kwargs):
            captured.append((system, user, workspace, kwargs))
            return AgentResult(fallback)

    monkeypatch.setattr(pipeline, "make_llm", lambda mode: Spy())
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.fill_demo_results(journey, 1)
    pipeline.weekly(journey)
    pipeline.baseline(journey)
    for system, user, workspace, kwargs in captured:
        manifest = json.loads((workspace.parent / f"{workspace.name}.manifest.json").read_text(encoding="utf-8"))
        if manifest["agent"] == "research":
            assert user == "\n".join(mock_data.FOOTPRINT["anonymous_question_draft"])
            assert "record.json" not in user
        else:
            assert "structured_output" in system and "파일에 결과를 쓰지 말고" in system
            assert all(name in user and pipeline._file_meaning(name) in user for name in manifest["files"])
    week2 = [row for row in captured if row[2].name == "task_author"][-1]
    assert all(name in week2[1] for name in ("tasks_week1.json", "results_week1.json", "week1_facts.json"))


def test_wrapup_versions_footprint_and_uses_guide_for_next_path(journey):
    _prepare(journey)
    old_footprint = store.load_json(journey, "footprint.json")
    old_research = store.load_json(journey, "research.json")
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    store.save_json(journey, "diary.json", [{"date": "2026-11-20", "note": "코드 연습"}])
    pipeline.run_demo_weeks(journey)
    root = store.journey_dir(journey)
    assert store.load_json(journey, "footprint.json") == old_footprint
    assert store.load_json(journey, "footprint_c1.json") == old_footprint
    assert store.load_json(journey, "research_c1.json") == old_research
    assert store.load_json(journey, "research_c2.json") == old_research
    assert len(store.load_json(journey, "footprint_c2.json")["items"]) == 3
    assert "F3" in store.load_json(journey, "next_plan.json")["weeks"][0]["items"][0]["evidence_refs"]
    footprints = [json.loads(path.read_text(encoding="utf-8")) for path in (root / "runs").rglob("footprint.manifest.json")]
    assert any("results_week1.json" in row["files"] and "results_week2.json" in row["files"]
               and "conditions.json" in row["files"] and "path_history.json" in row["files"]
               and "diary.json" in row["files"]
               for row in footprints)
    assert any(path.name == "guide_next.manifest.json" for path in (root / "runs").rglob("*.manifest.json"))
    assert store.load_json(journey, "path_history.json") == [store.load_json(journey, "path_entry.json")]


def test_next_plan_uses_agent_output_for_other_goal(journey, monkeypatch):
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", {"version": 2, "goal": "기타 배우기", "weeks": []})
    store.save_json(journey, "next_two_weeks.json", {"completed_tasks": 0, "passed_tests": 0})
    store.save_json(journey, "footprint_c2.json", store.load_json(journey, "footprint.json"))
    store.save_json(journey, "research_c2.json", store.load_json(journey, "research.json"))
    guitar = {"version": 1, "goal": "기타 코드 익히기", "weeks": [{"week": 3, "items": [
        {"id": "g1", "content": "첫 코드 연습", "evidence_refs": ["F1"]},
        {"id": "bad", "content": "근거 없는 항목", "evidence_refs": ["R99"]}]}]}
    monkeypatch.setattr(pipeline, "_invoke", lambda *args, **kwargs: (guitar, []))
    pipeline.next_plan(journey)
    saved = store.load_json(journey, "next_plan.json")
    assert saved["goal"] == "기타 코드 익히기"
    assert [item["id"] for item in saved["weeks"][0]["items"]] == ["g1"]
    assert store.load_json(journey, "validation/next_plan.json")["discarded_count"] == 1


def test_previous_plan_evidence_survives_new_cycle_and_wrapup_rerun(journey, monkeypatch):
    _prepare(journey)
    original = store.load_json(journey, "footprint.json")
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.fill_demo_results(journey, 1)
    pipeline.weekly(journey)
    pipeline.fill_demo_results(journey, 2)
    real_invoke = pipeline._invoke

    def changed_footprint(*args, **kwargs):
        if args[1] == "footprint" and "next_two_weeks.json" in args[2]:
            changed = json.loads(json.dumps(mock_data.FOOTPRINT, ensure_ascii=False))
            changed["items"][1]["content"] = "새 사이클의 다른 F2 내용"
            changed["items"].append({"number": 3, "content": "2주 결과", "evidence_dates": ["2026-11-20"]})
            return changed, []
        return real_invoke(*args, **kwargs)

    monkeypatch.setattr(pipeline, "_invoke", changed_footprint)
    pipeline.wrapup(journey)
    previous_plan = store.load_json(journey, "plan_v2.json", Plan)
    practical = store.load_json(journey, "red_pen_practical.json", RedPenReport)
    next_plan = store.load_json(journey, "next_plan.json", Plan)
    assert pipeline.resolve_plan_evidence(journey, previous_plan, "F2")["content"] == original["items"][1]["content"]
    assert pipeline.resolve_evidence(journey, practical, "F2")["content"] == original["items"][1]["content"]
    assert store.load_json(journey, "footprint_c2.json")["items"][1]["content"] == "새 사이클의 다른 F2 내용"
    assert previous_plan.source_reports["footprint"] == "footprint_c1.json"
    assert next_plan.source_reports["footprint"] == "footprint_c2.json"
    with pytest.raises(RuntimeError, match="덮어쓸 수 없습니다"):
        pipeline.footprint(journey, cycle=2)
    pipeline.wrapup(journey)
    assert store.load_json(journey, "footprint.json") == original
    assert len(store.load_json(journey, "path_history.json")) == 1


def test_all_skipped_or_partly_skipped_tests_are_incomplete(tmp_path):
    task = Task("skip", 1, "월요일", "test", "test", "pytest", "exercise_01.py", "test_exercise_01.py")
    source = tmp_path / task.practice_file
    source.write_text("def answer():\n    return 1\n", encoding="utf-8")
    test_file = tmp_path / task.test_file
    test_file.write_text("import pytest\n\n@pytest.mark.skip\ndef test_skipped():\n    assert True\n", encoding="utf-8")
    skipped = grade(task, source, tmp_path)
    assert skipped.completed is False
    assert skipped.observed_value == "0/1"
    assert skipped.skipped_count == 1
    test_file.write_text("import pytest\nfrom exercise_01 import answer\n\ndef test_passed():\n    assert answer() == 1\n\n@pytest.mark.skip\ndef test_skipped():\n    assert True\n", encoding="utf-8")
    mixed = grade(task, source, tmp_path)
    assert mixed.completed is False
    assert mixed.observed_value == "1/2"
    assert mixed.skipped_count == 1


def test_grading_uses_xml_counts_and_does_not_expose_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("SECRET_CANARY", "do-not-expose")
    task = Task("x", 1, "월요일", "test", "test", "pytest", "exercise_01.py", "test_exercise_01.py")
    source = tmp_path / task.practice_file
    source.write_text("print('99 passed')\n", encoding="utf-8")
    (tmp_path / task.test_file).write_text("import os\n\ndef test_secret():\n    assert os.getenv('SECRET_CANARY') is None\n\ndef test_misleading_output():\n    print('99 passed')\n    assert False\n", encoding="utf-8")
    result = grade(task, source, tmp_path)
    assert result.completed is False
    assert result.observed_value == "1/2"


def test_weekly_separates_missing_from_failed_tests_and_week_folders(journey, monkeypatch):
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    root = store.journey_dir(journey)
    original = (root / "exercises" / "week1" / "test_exercise_01.py").read_text(encoding="utf-8")
    store.save_json(journey, "results_week1.json", [{"task_id": "t1", "completed": False,
        "observed_value": "0/1", "checked_at": "2026-11-16", "test_log": "1 failed"}])
    facts = pipeline._week_facts(journey, 1)
    assert facts["failed_test_ids"] == ["t1"]
    assert facts["not_submitted_ids"] == ["t2", "t3"]
    pipeline.weekly(journey)
    assert (root / "exercises" / "week1" / "test_exercise_01.py").read_text(encoding="utf-8") == original
    assert (root / "exercises" / "week2").exists() is False  # mock week 2 has a text task
    week2_task = {**mock_data.TASKS["tasks"][0], "id": "t4", "week": 2}
    week2_test = "from exercise_01 import make_tensor\n\ndef test_changed():\n    assert make_tensor() == [4, 5, 6]\n"
    raw = {"sheet": {"week": 2, "tasks": [week2_task]},
           "files": [{"name": "exercise_01.py", "content": mock_data.EXERCISES["t1"][0]},
                     {"name": "test_exercise_01.py", "content": week2_test}],
           "solutions": [{"task_id": "t4", "content": "def make_tensor():\n    return [4, 5, 6]\n"}]}
    monkeypatch.setattr(pipeline, "_invoke", lambda *args, **kwargs: (raw, []))
    pipeline._author_tasks(journey, 2, "week1_facts.json")
    assert (root / "exercises" / "week1" / "test_exercise_01.py").read_text(encoding="utf-8") == original
    assert (root / "exercises" / "week2" / "test_exercise_01.py").read_text(encoding="utf-8") == week2_test


def test_mixed_engine_routes_agents_and_marks_codex_unrestricted(journey, monkeypatch):
    store.save_json(journey, "settings.json", {"engine": "claude-code+codex",
                                               "lineup": {"guide": "codex", "task_author": "codex"}})
    used = []

    class Fake:
        def __init__(self, mode):
            self.mode = mode

        def json(self, system, user, schema, fallback, workspace, **kwargs):
            used.append((workspace.name, self.mode))
            return AgentResult(fallback, fetched_urls=mock_data.URLS if kwargs.get("web") else [])

    monkeypatch.setattr(pipeline, "make_llm", Fake)
    _prepare(journey)
    engines = dict(used)
    assert engines == {"footprint": "claude-code", "research": "claude-code", "guide_v1": "codex",
                       "practical": "claude-code", "experience": "claude-code", "guide_v2": "codex"}
    for path in (store.journey_dir(journey) / "runs").rglob("*.manifest.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        assert manifest["engine"] == engines[manifest["agent"]]
        assert manifest["restricted"] is (manifest["engine"] != "codex")
        if manifest["engine"] == "codex":
            assert manifest["tools"] == ["Codex read-only sandbox"]


def test_week2_adjustments_kept_only_when_backed_by_week1_facts(journey):
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    assert store.load_json(journey, "tasks_week1.json", TaskSheet).adjustments == []
    pipeline.run_demo_weeks(journey)
    facts = store.load_json(journey, "week1_facts.json")
    assert facts["frequently_broken_days"] == ["월요일"]
    [kept] = store.load_json(journey, "tasks_week2.json", TaskSheet).adjustments
    assert (kept.task_id, kept.strategy, kept.based_on) == ("t4", "분량 줄이기", "월요일")


def test_validate_adjustments_drops_unbacked_changes():
    facts = {"incomplete_task_ids": ["t2", "t3"], "not_submitted_ids": ["t3"],
             "frequently_broken_days": ["수요일"]}
    raw = [
        {"task_id": "t5", "strategy": "재도전", "based_on": "t2", "reason": "shape 다시"},
        {"task_id": "t6", "strategy": "당기기", "based_on": "t3", "reason": "못 낸 과제"},
        {"task_id": "t5", "strategy": "분량 줄이기", "based_on": "수요일", "reason": "수요일 축소"},
        {"task_id": "t5", "strategy": "재도전", "based_on": "t1", "reason": "통과한 과제"},
        {"task_id": "t5", "strategy": "당기기", "based_on": "t2", "reason": "제출은 했음"},
        {"task_id": "t5", "strategy": "분량 줄이기", "based_on": "금요일", "reason": "근거 없음"},
        {"task_id": "t9", "strategy": "재도전", "based_on": "t2", "reason": "없는 과제"},
        {"task_id": "t5", "strategy": "휴식", "based_on": "t2", "reason": "없는 전략"},
        {"task_id": "t5", "strategy": "재도전", "based_on": "t2", "reason": " "},
    ]
    kept, dropped = pipeline._validate_adjustments(raw, {"t5", "t6"}, facts)
    assert [(a.task_id, a.strategy) for a in kept] == [("t5", "재도전"), ("t6", "당기기"), ("t5", "분량 줄이기")]
    assert [d["reason"] for d in dropped] == ["지난주 사실에 없는 근거"] * 3 + [
        "이번 주에 없는 과제", "알 수 없는 조정 전략", "조정 이유 없음"]
    assert pipeline._validate_adjustments(raw[:1], {"t5"}, None)[0] == []


def test_comparison_rows_count_only_saved_facts():
    from giljabi import ui
    from giljabi.schemas import RedPen
    guide = Plan.from_dict(mock_data.V2)
    pens = [RedPen("P1", "현실 검토자", "a1", "시간 부족", ["F1"])]
    baseline = dict(mock_data.BASELINE, self_review=["F2를 보면 수학이 문제", "너무 많다"])
    rows = {row["비교"]: (row["단일 에이전트"], row["길잡이"]) for row in ui.comparison_rows(baseline, guide, pens)}
    assert rows["검토 지적 수"] == ("2", "1")
    assert rows["근거 번호가 붙은 지적"] == ("1", "1")
    assert rows["계획 항목 수"][0] == "2"
    assert rows["어떤 지적을 반영했는지 표시된 항목"][0] == "0"
