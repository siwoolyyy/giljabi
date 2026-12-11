"""A user can complete the mock journey from Streamlit alone."""
from __future__ import annotations

import time
from pathlib import Path

from streamlit.testing.v1 import AppTest

from giljabi import jobs, mock_data, ui
from giljabi.store import load_json


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def _button(app: AppTest, label: str):
    return next(button for button in app.button if button.label == label)


def _widget(widgets, identifier: str):
    return next(widget for widget in widgets
                if widget.label == identifier or getattr(widget, "key", None) == identifier)


def _assert_clean(app: AppTest) -> None:
    assert not app.exception, [str(x.value) for x in app.exception]


def _wait_done(journey: str) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        status = jobs.read_status(journey)
        if status and status["state"] in {"done", "error"}:
            assert status["state"] == "done", status
            return
        time.sleep(0.1)
    raise AssertionError("background stage did not finish")


def test_mock_journey_in_streamlit(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    monkeypatch.setenv("GILJABI_SYNC_JOBS", "1")
    app = AppTest.from_file(APP_PATH, default_timeout=60).run()
    _assert_clean(app)
    _widget(app.text_input, "해보고 싶은 것").set_value("PyTorch 기초 공부")
    _button(app, "여정 시작").click().run()
    _assert_clean(app)
    journey = app.session_state["journey"]
    assert journey
    assert any("웹에 보낼 질문 승인" in heading.value for heading in app.header)
    _widget(app.text_input, "question_1_0").set_value("익명화한 첫 질문")
    _button(app, "선택한 질문 승인").click().run()
    _assert_clean(app)
    assert load_json(journey, "approved_questions.json")[0] == "익명화한 첫 질문"
    _assert_clean(app)
    assert any("빨간펜 P1" in error.value for error in app.error)
    assert any("반영한 빨간펜" in success.value for success in app.success)
    assert any("스냅샷: footprint_c1.json" in caption.value for caption in app.caption)
    assert any(row["에이전트"] == "research" and row["웹"] == "○" and row["받은 파일"] == "없음"
               for row in ui.manifest_rows(journey))
    _widget(app.toggle, "compare_mode").set_value(True).run()
    _button(app, "단일 에이전트 계획 만들기").click().run()
    _assert_clean(app)
    assert any("단일 에이전트 · 자기 검토" in subheader.value for subheader in app.subheader)
    assert any("검토자가 잡았는데" in subheader.value for subheader in app.subheader)
    _widget(app.toggle, "compare_mode").set_value(False).run()
    _button(app, "이대로 시작").click().run()
    _assert_clean(app)
    assert any("1주차 과제" in heading.value for heading in app.header)
    assert any("AI가 생성한 pytest" in warning.value for warning in app.warning)
    _widget(app.text_area, "answer_1_t1").set_value(mock_data.ANSWER["t1"])
    _button(app, "채점 실행").click().run()
    _assert_clean(app)
    assert any("결과: 통과" in text.value for text in app.markdown)
    assert load_json(journey, "results_week1.json")[0]["completed"] is True
    original_results = load_json(journey, "results_week1.json")
    _widget(app.toggle, "test_mode").set_value(True).run()
    _button(app, "연습용 여정에서 가짜 2주 결산").click().run()
    _assert_clean(app)
    practice = app.session_state["journey"]
    assert practice != journey
    assert load_json(journey, "results_week1.json") == original_results
    _wait_done(practice)
    app.run()
    _assert_clean(app)
    assert any("걸어온 길" in heading.value for heading in app.header)
    assert load_json(practice, "path_history.json")[0]["marker"] == "●"
    _button(app, "다음 2주 시작").click().run()
    _assert_clean(app)
    assert any("웹에 보낼 질문 승인" in heading.value for heading in app.header)
    _widget(app.text_input, "question_2_0").set_value("두 번째 사이클 질문")
    _button(app, "선택한 질문 승인").click().run()
    _assert_clean(app)
    assert load_json(practice, "approved_questions_c2.json")[0] == "두 번째 사이클 질문"
    assert any("다음 2주 계획 · 빨간펜 검토" in heading.value for heading in app.header)
    assert any("스냅샷: research_c2_approved.json" in caption.value for caption in app.caption)
    _button(app, "다음 2주 계획 확정").click().run()
    assert load_json(practice, "confirmed_plan_c2.json")["version"] == 2
    # A new app session recovers the journey from its persisted folder.
    reopened = AppTest.from_file(APP_PATH, default_timeout=60).run()
    _widget(reopened.button, f"open_{practice}").click().run()
    _assert_clean(reopened)
    assert any("걸어온 길" in heading.value for heading in reopened.header)


def test_all_skipped_is_shown_as_incomplete():
    from views.journey import _result_label

    assert _result_label({"completed": False, "observed_value": "0/2", "skipped_count": 2}) == "미완료(건너뜀)"
    assert _result_label({"completed": False, "observed_value": "1/2", "skipped_count": 1}) == "미완료"


def test_dead_running_job_shows_retry(tmp_path, monkeypatch):
    from giljabi.store import save_json

    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    monkeypatch.setenv("GILJABI_SYNC_JOBS", "1")
    journey = ui.new_journey("죽은 작업", {}, "mock")
    save_json(journey, "status.json", {"stage": "footprint", "state": "running", "pid": 999999,
                                       "message": "시작 중"})
    app = AppTest.from_file(APP_PATH, default_timeout=60).run()
    _widget(app.selectbox, "journey_selection").set_value(journey).run()
    _assert_clean(app)
    assert any("작업이 중단되었습니다" in error.value for error in app.error)
    _button(app, "단계 다시 시도").click().run()
    _assert_clean(app)
    assert any("웹에 보낼 질문 승인" in heading.value for heading in app.header)


def test_failed_stage_visible_on_tasks_and_history(tmp_path, monkeypatch):
    from giljabi.store import save_json

    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    journey = ui.new_journey("실패 표시", {}, "mock")
    save_json(journey, "tasks_week1.json", {"week": 1, "tasks": []})
    save_json(journey, "status.json", {"stage": "weekly", "state": "error", "error": "sample failure"})
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    _widget(app.selectbox, "journey_selection").set_value(journey).run()
    _assert_clean(app)
    assert any("weekly 단계 실패" in error.value for error in app.error)
    _button(app, "단계 다시 시도")
    save_json(journey, "path_history.json", [{"period": "1–2주", "goal": "실패 표시", "marker": "◐",
                                             "completed_tasks": 1, "passed_tests": 0}])
    save_json(journey, "status.json", {"stage": "next_plan", "state": "error", "error": "sample failure"})
    app.run()
    _assert_clean(app)
    assert any("next_plan 단계 실패" in error.value for error in app.error)
    _button(app, "단계 다시 시도")
    _button(app, "다음 2주 초안 만들기")


def test_week2_screen_shows_checked_adjustments(tmp_path, monkeypatch):
    from giljabi import pipeline
    from giljabi.store import save_json

    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    journey = ui.new_journey("PyTorch 기초", {}, "mock")
    pipeline.footprint(journey)
    save_json(journey, "approved_questions.json", mock_data.FOOTPRINT["anonymous_question_draft"])
    pipeline.research(journey)
    pipeline.plan(journey)
    save_json(journey, "confirmed_plan.json", load_json(journey, "plan_v2.json"))
    pipeline.tasks(journey)
    pipeline.fill_demo_results(journey, 1)
    pipeline.weekly(journey)
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    _widget(app.selectbox, "journey_selection").set_value(journey).run()
    _assert_clean(app)
    assert any("2주차 과제" in heading.value for heading in app.header)
    assert any("분량 줄이기" in box.value and "월요일" in box.value for box in app.info)


def test_password_gate_blocks_until_correct(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    monkeypatch.setenv("GILJABI_PASSWORD", "demo-1234")
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    _assert_clean(app)
    assert not any(widget.label == "해보고 싶은 것" for widget in app.text_input)
    _widget(app.text_input, "비밀번호").set_value("wrong")
    _button(app, "들어가기").click().run()
    assert any("맞지 않습니다" in error.value for error in app.error)
    _widget(app.text_input, "비밀번호").set_value("demo-1234")
    _button(app, "들어가기").click().run()
    _assert_clean(app)
    assert any(widget.label == "해보고 싶은 것" for widget in app.text_input)


def test_live_mode_requires_password_and_selects_real_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("GILJABI_REAL_ENGINES_ONLY", "1")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    monkeypatch.delenv("GILJABI_PASSWORD", raising=False)
    app = AppTest.from_file(APP_PATH).run()
    _assert_clean(app)
    assert any("비밀번호가 설정되지 않았습니다" in error.value for error in app.error)
    assert not app.selectbox

    (tmp_path / "giljabi-password").write_text("test-password\n", encoding="utf-8")
    app.run()
    _widget(app.text_input, "비밀번호").set_value("test-password")
    _button(app, "들어가기").click().run()
    _assert_clean(app)
    engine = _widget(app.selectbox, "엔진")
    assert engine.value == "claude-code+codex"
    assert "mock" not in engine.options
    assert not any(toggle.key == "test_mode" for toggle in app.toggle)
