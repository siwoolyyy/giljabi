"""A user can complete the mock journey from Streamlit alone."""
from __future__ import annotations

from streamlit.testing.v1 import AppTest

from giljabi import mock_data, ui
from giljabi.store import load_json


def _button(app: AppTest, label: str):
    return next(button for button in app.button if button.label == label)


def _widget(widgets, identifier: str):
    return next(widget for widget in widgets
                if widget.label == identifier or getattr(widget, "key", None) == identifier)


def _assert_clean(app: AppTest) -> None:
    assert not app.exception, [str(x.value) for x in app.exception]


def test_mock_journey_in_streamlit(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    monkeypatch.setenv("GILJABI_SYNC_JOBS", "1")
    app = AppTest.from_file("app.py", default_timeout=60).run()
    _assert_clean(app)
    _widget(app.text_input, "해보고 싶은 것").set_value("PyTorch 기초 공부")
    _button(app, "여정 시작").click().run()
    _assert_clean(app)
    journey = app.session_state["journey"]
    assert journey
    assert any("웹에 보낼 질문 승인" in heading.value for heading in app.header)
    _widget(app.text_input, "question_0").set_value("익명화한 첫 질문")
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
    _widget(app.toggle, "test_mode").set_value(True).run()
    _button(app, "가짜 2주 기록 채우고 결산").click().run()
    _assert_clean(app)
    assert any("걸어온 길" in heading.value for heading in app.header)
    assert load_json(journey, "path_history.json")[0]["marker"] == "●"
    # A new app session recovers the journey from its persisted folder.
    reopened = AppTest.from_file("app.py", default_timeout=60).run()
    _widget(reopened.selectbox, "journey_selection").set_value(journey).run()
    _assert_clean(reopened)
    assert any("걸어온 길" in heading.value for heading in reopened.header)


def test_all_skipped_is_shown_as_incomplete():
    from views.journey import _result_label

    assert _result_label({"completed": False, "observed_value": "0/2", "skipped_count": 2}) == "미완료(건너뜀)"
    assert _result_label({"completed": False, "observed_value": "1/2", "skipped_count": 1}) == "미완료"
