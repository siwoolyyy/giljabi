import json
from pathlib import Path

import pytest

from giljabi import jobs, mock_data, pipeline, store
from giljabi.grading import grade, grade_and_record
from giljabi.schemas import TaskSheet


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
    assert {"footprint", "research", "plan", "tasks", "weekly", "wrapup", "baseline"} <= set(jobs.STAGES)
    _prepare(journey)
    store.save_json(journey, "confirmed_plan.json", store.load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.run_demo_weeks(journey)
    pipeline.baseline(journey)
    root = store.journey_dir(journey)
    for name in ["footprint.json", "research.json", "plan_v1.json", "red_pen_practical.json",
                 "red_pen_experience.json", "plan_v2.json", "tasks_week1.json",
                 "tasks_week2.json", "week1_summary.json", "path_entry.json",
                 "next_two_weeks.json", "next_plan.json", "baseline.json"]:
        assert (root / name).is_file(), name
    assert len(store.load_json(journey, "red_pen_practical.json")["items"]) == 2
    assert len(store.load_json(journey, "red_pen_experience.json")["items"]) == 2
    assert len(store.load_json(journey, "tasks_week1.json")["tasks"]) == 3
    assert all((root / "exercises" / f"exercise_0{i}.py").is_file() for i in range(1, 4))
    assert store.load_json(journey, "path_entry.json")["marker"] == "●"
    assert [week["week"] for week in store.load_json(journey, "next_plan.json")["weeks"]] == [3, 4]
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
    assert report.failure_cases == ["못 찾음"]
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
    root = store.journey_dir(journey) / "exercises"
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
    assert facts["frequently_broken_days"] == ["Monday"]
