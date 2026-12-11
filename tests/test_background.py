"""Subprocess and submission safety checks missing from the UI-only test path."""
from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from giljabi import jobs, pipeline, ui
from giljabi.store import journey_dir, load_json


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_real_subprocess_registers_footprint(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    monkeypatch.delenv("GILJABI_SYNC_JOBS", raising=False)
    journey = ui.new_journey("백그라운드 회귀", {}, "mock")
    process = jobs.start_job(journey, "footprint")
    assert process.wait(timeout=30) == 0
    assert jobs.read_status(journey)["state"] == "done"
    assert (journey_dir(journey) / "footprint.json").is_file()


def test_app_background_footprint(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    monkeypatch.delenv("GILJABI_SYNC_JOBS", raising=False)
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    next(widget for widget in app.text_input if widget.label == "해보고 싶은 것").set_value("백그라운드 앱")
    next(button for button in app.button if button.label == "여정 시작").click().run()
    journey = app.session_state["journey"]
    assert journey
    # The detached process may still be running after AppTest's synchronous script ends.
    import time
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and jobs.read_status(journey)["state"] == "running":
        time.sleep(0.1)
    assert jobs.read_status(journey)["state"] == "done"
    reopened = AppTest.from_file(APP_PATH, default_timeout=30).run()
    next(widget for widget in reopened.selectbox if widget.label == "여정 선택").set_value(journey).run()
    assert not reopened.exception
    assert any("웹에 보낼 질문 승인" in heading.value for heading in reopened.header)


def test_unsafe_task_id_is_replaced_and_submission_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("GILJABI_DATA", str(tmp_path))
    raw = {"sheet": {"week": 1, "tasks": [{"id": "../../outside", "week": 1,
        "day": "월요일", "work": "three lines", "criterion_type": "text", "criterion_value": 3}]},
        "files": [], "solutions": []}
    sanitized = pipeline._normalize_task_ids(raw)
    assert sanitized["sheet"]["tasks"][0]["id"] == "task_1"
    assert raw["sheet"]["tasks"][0]["id"] == "../../outside"
    monkeypatch.setattr(pipeline, "_invoke", lambda *args, **kwargs: (raw, []))
    pipeline._author_tasks("safe", 1)
    assert load_json("safe", "tasks_week1.json")["tasks"][0]["id"] == "task_1"
    with pytest.raises(ValueError):
        ui.save_submission("safe", 1, "../../outside", "answer.py", b"code")
    assert not (tmp_path / "outside").exists()
