"""Human-facing flow from a new goal through a two week path."""
from __future__ import annotations

import os
from datetime import date

import streamlit as st

from giljabi import pipeline
from giljabi.engine import AGENT_ENGINES, CODEX_ROLE_LABELS, DEFAULT_LINEUP, ENGINES
from giljabi.grading import grade_and_record
from giljabi.schemas import Plan, RedPenReport, TaskSheet
from giljabi.store import journey_dir, load_json, save_json
from giljabi import ui
from views import style

ADJUSTMENT_ICONS = {"재도전": "🔁", "당기기": "⏩", "분량 줄이기": "🪶"}


QUESTIONS = (
    "평일에 쓸 수 있는 시간은?", "주말에 비는 시간은?", "머리가 맑은 시간대는?",
    "예전에 그만둔 일과 이유는?", "지금 수준과 주당 쓸 수 있는 시간은?",
)


def _jump() -> None:
    st.rerun()


def _launch(journey: str, name: str, *, background: bool = False) -> None:
    try:
        ui.stage(journey, name, background=background)
    except Exception as exc:
        st.error(f"{name} 단계 실행 실패: {exc}")
    else:
        _jump()


def _difference() -> None:
    with st.expander("웹 챗봇과 무엇이 다른가요?"):
        st.table([
            {"": "이어 가기", "웹 챗봇": "상황을 다시 설명", "길잡이": "기록과 과제 결과로 다음 계획 조정"},
            {"": "확인", "웹 챗봇": "자기 보고", "길잡이": "실제 제출물과 결과 (코드 과제는 자동 채점)"},
            {"": "검토", "웹 챗봇": "작성자가 스스로 검토", "길잡이": "정보가 다른 두 검토자의 빨간펜"},
            {"": "개인정보", "웹 챗봇": "기록과 검색이 한 대화", "길잡이": "기록을 보는 AI는 웹 금지; 웹 AI는 기록 파일 없음"},
            {"": "남는 것", "웹 챗봇": "대화 기록", "길잡이": "로컬 과제 이력과 걸어온 길"},
        ])


def _home() -> None:
    st.header("새 여정 시작")
    st.caption("목표만 적으면 됩니다. 처음 질문은 모두 건너뛸 수 있습니다.")
    real_only = os.environ.get("GILJABI_REAL_ENGINES_ONLY") == "1"
    engines = ENGINES[1:] if real_only else ENGINES
    default_engine = "claude-code+codex" if real_only else "mock"
    engine = st.selectbox("엔진", engines, index=engines.index(default_engine))
    lineup: dict[str, str] = {}
    if engine == "claude-code+codex":
        st.caption("에이전트별 엔진 (로그인된 Claude Code·Codex 사용). 발자국 읽는 이·앞서 다녀온 이·두 검토자는 "
                   "읽기 격리와 웹 URL 확인이 필요해 Claude Code로 고정합니다.")
        labels = {"claude-code": "Claude Code", "codex": "Codex"}
        for role, label in CODEX_ROLE_LABELS.items():
            lineup[role] = st.selectbox(label, AGENT_ENGINES, index=AGENT_ENGINES.index(DEFAULT_LINEUP[role]),
                                        format_func=labels.get, key=f"engine_{role}")
    with st.form("new_journey"):
        goal = st.text_input("해보고 싶은 것", placeholder="예: PyTorch 기초 공부")
        answers = {question: st.text_input(question) for question in QUESTIONS}
        submitted = st.form_submit_button("여정 시작")
    if submitted:
        if not goal.strip():
            st.error("목표를 입력해 주세요.")
        else:
            journey = ui.new_journey(goal, answers, engine, lineup)
            st.session_state.switch_to = journey
            _launch(journey, "footprint")
    existing = ui.journeys()
    if existing:
        st.subheader("이어 갈 여정")
        for journey in existing:
            record = load_json(journey, "record.json")
            if st.button(f"{record['goal']} · {journey}", key=f"open_{journey}"):
                st.session_state.switch_to = journey
                _jump()
    _difference()


def _progress(journey: str, next_stage: str | None = None) -> None:
    status = ui.stage_status(journey)
    st.header("진행 상태")
    if status:
        st.write(f"단계: {status.get('stage', '—')} · {status.get('message', '—')}")
        if status.get("state") == "running":
            st.progress(0.5, text="백그라운드에서 작업 중")
        elif status.get("state") == "error":
            st.error(status.get("error") or "단계 실행 실패")
        elif status.get("state") == "done":
            st.success("단계 완료")
    else:
        st.warning("진행 기록이 없습니다.")
    if st.button("상태 새로고침"):
        _jump()
    st.caption("화면은 status.json을 읽습니다. 앱을 닫아도 작업 결과는 로컬 파일에 남습니다.")
    if next_stage and status and status.get("state") == "done":
        if st.button(f"다음 단계: {next_stage}"):
            _launch(journey, next_stage)


@st.fragment(run_every="3s")
def _progress_fragment(journey: str, next_stage: str | None = None) -> None:
    status = ui.stage_status(journey)
    if status and status.get("state") != "running":
        st.rerun(scope="app")
    _progress(journey, next_stage)


def _questions(journey: str, *, cycle: int = 1) -> None:
    st.header("웹에 보낼 질문 승인")
    footprint = load_json(journey, "footprint.json" if cycle == 1 else f"footprint_c{cycle}.json")
    st.caption("질문을 체크하거나 수정하고, 보내고 싶지 않은 질문은 삭제하세요.")
    st.write("보내지 않는 정보: " + ", ".join(footprint.get("omitted_information", [])))
    with st.form(f"question_approval_c{cycle}"):
        selected = []
        for index, question in enumerate(footprint["anonymous_question_draft"]):
            col1, col2, col3 = st.columns([1, 1, 8])
            with col1:
                keep = st.checkbox("보냄", value=True, key=f"keep_{cycle}_{index}")
            with col2:
                remove = st.checkbox("삭제", key=f"remove_{cycle}_{index}")
            with col3:
                edited = st.text_input(f"질문 {index + 1}", value=question, key=f"question_{cycle}_{index}")
            if keep and not remove and edited.strip():
                selected.append(edited.strip())
        approved = st.form_submit_button("선택한 질문 승인")
    if approved:
        if not selected:
            st.error("보낼 질문을 하나 이상 선택해 주세요.")
        else:
            save_json(journey, "approved_questions.json" if cycle == 1 else
                      f"approved_questions_c{cycle}.json", selected)
            _launch(journey, "research" if cycle == 1 else f"research_c{cycle}")


def _evidence(journey: str, document: Plan | RedPenReport, refs: list[str], prefix: str) -> None:
    for ref in refs:
        with st.expander(f"근거 {ref} · 보고서 원문", expanded=False):
            try:
                item = pipeline.resolve_evidence(journey, document, ref)
            except (KeyError, FileNotFoundError) as exc:
                st.warning(f"근거를 찾을 수 없습니다: {exc}")
            else:
                st.write(item["content"])
                if item.get("url"):
                    st.write(item["url"])
                if item.get("quote"):
                    st.caption(f"인용: {item['quote']}")
                if item.get("evidence_dates"):
                    st.caption("기록 날짜: " + ", ".join(item["evidence_dates"]))
                source = document.source_reports.get("footprint" if ref.startswith("F") else "research")
                if source:
                    st.caption(f"스냅샷: {source}")


def _plan_items(journey: str, plan: Plan, pens: list | None = None, *, cycle: int = 1) -> None:
    for week in plan.weeks:
        st.subheader(f"{week.week}주차")
        for item in week.items:
            st.markdown(f"**{item.id}** · {item.content}")
            st.caption("근거: " + ", ".join(item.evidence_refs))
            _evidence(journey, plan, item.evidence_refs, item.id)
            for pen in pens or []:
                if pen.target_item_id == item.id:
                    st.error(f"빨간펜 {pen.id} · {pen.reviewer}: {pen.criticism} (근거 {', '.join(pen.evidence_refs)})")
                    kind = "red_pen_practical" if pen.id.startswith("P") else "red_pen_experience"
                    report_name = f"{kind}.json" if cycle == 1 else f"{kind}_c{cycle}.json"
                    report = load_json(journey, report_name, RedPenReport)
                    _evidence(journey, report, pen.evidence_refs, pen.id)
            if item.applied_red_pens:
                st.success("반영한 빨간펜: " + ", ".join(item.applied_red_pens))


def _plan(journey: str, *, cycle: int = 1) -> None:
    st.header("2주 계획 · 빨간펜 검토" if cycle == 1 else "다음 2주 계획 · 빨간펜 검토")
    suffix = "" if cycle == 1 else f"_c{cycle}"
    v1 = load_json(journey, f"plan_v1{suffix}.json", Plan)
    v2 = load_json(journey, f"plan_v2{suffix}.json", Plan)
    pens = (load_json(journey, f"red_pen_practical{suffix}.json", RedPenReport).items +
            load_json(journey, f"red_pen_experience{suffix}.json", RedPenReport).items)
    st.metric("검증으로 버려진 항목", ui.validation_count(journey, *(f"{name}{suffix}" for name in
        ("research", "plan_v1", "red_pen_practical", "red_pen_experience", "plan_v2"))))
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("초안 v1")
        _plan_items(journey, v1, pens, cycle=cycle)
    with col2:
        st.subheader("수정안 v2")
        _plan_items(journey, v2)
    st.caption("계획 확정 뒤 과제를 만들 때 AI 생성 테스트와 참고 정답이 내 컴퓨터에서 먼저 실행되어 검증됩니다.")
    if st.button("이대로 시작" if cycle == 1 else "다음 2주 계획 확정", type="primary"):
        ui.confirm_plan(journey, cycle=cycle)
        if cycle == 1:
            _launch(journey, "tasks")
        else:
            _jump()
    with st.expander("내가 고치기"):
        with st.form(f"edit_plan_c{cycle}"):
            edits = {item.id: st.text_area(f"{week.week}주차 · {item.id}", item.content,
                                           key=f"edit_{cycle}_{item.id}")
                     for week in v2.weeks for item in week.items}
            if st.form_submit_button("수정 계획 확정"):
                try:
                    ui.confirm_plan(journey, edits, cycle=cycle)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    if cycle == 1:
                        _launch(journey, "tasks")
                    else:
                        _jump()


def _permissions(journey: str) -> None:
    with st.expander("에이전트 권한표 · 누가 무엇을 받았나"):
        rows = ui.manifest_rows(journey)
        if rows:
            st.table(rows)
        else:
            st.caption("아직 실행 매니페스트가 없습니다.")


def _result_label(result: dict) -> str:
    if result.get("completed"):
        return "통과"
    if result.get("skipped_count", 0) and result.get("observed_value") == f"0/{result['skipped_count']}":
        return "미완료(건너뜀)"
    return "미완료"


def _task(journey: str, week: int, task, result: dict | None) -> None:
    st.markdown(f"**{task.day} · {task.work}** (`{task.criterion_type}`: {task.criterion_value})")
    validation_name = f"validation/tasks_week{week}.json"
    if ui.exists(journey, validation_name):
        reasons = [x["reason"] for x in load_json(journey, validation_name).get("discarded", [])
                   if x.get("task_id") == task.id]
        if reasons:
            st.warning("검증으로 코드 과제가 강등됨: " + "; ".join(dict.fromkeys(reasons)))
    if result:
        st.write(f"결과: {_result_label(result)} · {result.get('observed_value', '—')}")
        if result.get("test_log"):
            with st.expander("채점 로그"):
                st.code(result["test_log"])
    observed = None
    if task.criterion_type == "test":
        st.warning("AI가 생성한 pytest 테스트 코드를 앱을 실행하는 컴퓨터에서 자동 실행합니다. 제출 전 아래 파일 내용을 확인하세요.")
        root = journey_dir(journey) / "exercises" / f"week{week}"
        for filename in (task.practice_file, task.test_file):
            if filename:
                source = root / filename
                if source.is_file():
                    content = source.read_text(encoding="utf-8")
                    with st.expander(f"{filename} 내용 보기"):
                        st.code(content, language="python")
                    st.download_button(f"{filename} 다운로드", content, file_name=filename,
                                       mime="text/x-python", key=f"dl_{week}_{task.id}_{filename}")
        pasted = st.text_area("내 풀이 붙여넣기", key=f"answer_{week}_{task.id}")
        uploaded = st.file_uploader("내 풀이 .py 업로드", type=["py"], key=f"code_{week}_{task.id}")
        if uploaded:
            observed = ui.save_submission(journey, week, task.id, task.practice_file, uploaded.getvalue())
        elif pasted.strip():
            observed = ui.save_submission(journey, week, task.id, task.practice_file, pasted.encode("utf-8"))
    elif task.criterion_type == "count":
        observed = st.number_input("완료 개수", min_value=0, step=1, key=f"count_{week}_{task.id}")
    elif task.criterion_type == "upload":
        uploaded = st.file_uploader("결과 파일 업로드", key=f"upload_{week}_{task.id}")
        if uploaded:
            observed = ui.save_submission(journey, week, task.id, uploaded.name, uploaded.getvalue())
    else:
        observed = st.text_area("세 줄 정리", key=f"text_{week}_{task.id}")
    if st.button("채점 실행" if task.criterion_type == "test" else "결과 저장", key=f"grade_{week}_{task.id}"):
        if observed is None and task.criterion_type in {"test", "upload"}:
            st.error("먼저 파일 또는 풀이를 제출해 주세요.")
        else:
            try:
                grade_and_record(journey, week, task.id, observed)
            except Exception as exc:
                st.error(f"채점 실패: {exc}")
            else:
                _jump()


def _condition(journey: str) -> None:
    with st.expander("오늘 컨디션 체크 · 5초"):
        mood = st.radio("오늘의 이모지", ["🙂", "😐", "😫", "😞"], horizontal=True)
        note = st.text_input("한 줄 메모 (선택)")
        if st.button("컨디션 저장"):
            existing = load_json(journey, "conditions.json") if ui.exists(journey, "conditions.json") else []
            today = date.today().isoformat()
            save_json(journey, "conditions.json", [x for x in existing if x.get("date") != today] +
                      [{"date": today, "mood": mood, "note": note}])
            st.success("저장했습니다.")


def _tasks(journey: str, week: int) -> None:
    st.header(f"{week}주차 과제")
    sheet = load_json(journey, f"tasks_week{week}.json", TaskSheet)
    if week == 2 and ui.exists(journey, "week1_summary.json"):
        summary = load_json(journey, "week1_summary.json")
        with st.expander("1주차 결과와 조정", expanded=True):
            st.write(f"완료 과제 {summary['completed_count']}개 · 통과 테스트 {summary['passed_test_count']}개")
            st.caption("코드가 계산한 1주차 사실")
            for note in summary["adjustment_notes"]:
                st.write("- " + note)
            st.caption("과제 출제자가 이 사실을 보고 바꾼 것 · 사실과 맞지 않는 조정은 코드가 지웠습니다")
            if not sheet.adjustments:
                st.write("- 조정 없음")
            for change in sheet.adjustments:
                source = change.based_on if change.strategy == "분량 줄이기" else f"1주차 {change.based_on}"
                st.info(f"**{ADJUSTMENT_ICONS[change.strategy]} {change.strategy}** · "
                        f"이번 주 {change.task_id} ← {source}  \n{change.reason}")
    results = ({x["task_id"]: x for x in load_json(journey, f"results_week{week}.json")}
               if ui.exists(journey, f"results_week{week}.json") else {})
    for task in sheet.tasks:
        with st.container(border=True):
            _task(journey, week, task, results.get(task.id))
    _condition(journey)
    if week == 1:
        if st.button("주간 결과 → 다음 주 과제 생성", type="primary"):
            ui.ensure_results(journey, 1)
            _launch(journey, "weekly")
    else:
        if st.button("2주 결산 → 걸어온 길", type="primary"):
            ui.ensure_results(journey, 2)
            _launch(journey, "wrapup")


def _history(journey: str) -> None:
    st.header("걸어온 길")
    history = load_json(journey, "path_history.json")
    st.caption("● 달성 · ◐ 일부 완료 · ✕ 중단")
    for entry in history:
        st.markdown(f"### {entry['marker']} {entry['period']} · {entry['goal']}")
        st.write(f"완료 과제 {entry['completed_tasks']}개 · 통과 테스트 {entry['passed_tests']}개")
    st.metric("누적 완료 과제", sum(x["completed_tasks"] for x in history))
    st.metric("누적 통과 테스트", sum(x["passed_tests"] for x in history))
    if ui.exists(journey, "next_plan.json"):
        st.subheader("다음 2주 길 초안")
        _plan_items(journey, load_json(journey, "next_plan.json", Plan))
        if ui.exists(journey, "confirmed_plan_c2.json"):
            st.success("다음 2주 계획을 확정했습니다.")
        elif not ui.exists(journey, "cycle_state.json") and st.button("다음 2주 시작", type="primary"):
            save_json(journey, "cycle_state.json", {"cycle": 2})
            _jump()
    elif not ui.exists(journey, "confirmed_plan_c2.json"):
        st.warning("다음 2주 초안이 아직 없습니다.")
        if st.button("다음 2주 초안 만들기", type="primary"):
            ready = all(ui.exists(journey, name) for name in
                        ("next_two_weeks.json", "footprint_c2.json", "research_c2.json"))
            _launch(journey, "next_plan" if ready else "wrapup")


def _error_banner(journey: str, status: dict | None) -> None:
    if status and status.get("state") == "error":
        st.error(f"{status.get('stage', '작업')} 단계 실패: {status.get('error') or '알 수 없는 오류'}")
        if st.button("단계 다시 시도"):
            _launch(journey, status["stage"], background=status["stage"] == "demo")


def _comparison(journey: str) -> None:
    st.header("비교 모드 · 같은 입력")
    st.caption("처음 질문 답, 발자국보고서, 조사보고서를 단일 에이전트에도 주고 자기 검토 계획과 비교합니다.")
    if not ui.exists(journey, "baseline.json"):
        if st.button("단일 에이전트 계획 만들기", type="primary"):
            _launch(journey, "baseline")
        return
    baseline = load_json(journey, "baseline.json")
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("단일 에이전트 · 자기 검토")
        for note in baseline["self_review"]:
            st.write("- " + note)
        _plan_items(journey, Plan.from_dict(baseline["revised_plan"]))
    with col2:
        st.subheader("길잡이 · 독립 검토 v2")
        _plan_items(journey, load_json(journey, "plan_v2.json", Plan))
    pens = [pen for name in ("red_pen_practical.json", "red_pen_experience.json")
            for pen in load_json(journey, name, RedPenReport).items]
    guide = load_json(journey, "plan_v2.json", Plan)
    st.subheader("숫자로 보기")
    st.caption("모두 저장된 파일에서 코드가 센 값입니다.")
    st.table(ui.comparison_rows(baseline, guide, pens))
    st.subheader("검토자가 잡았는데 단일 에이전트가 놓친 것")
    st.caption("단일 에이전트 계획에 이 문제가 그대로 남아 있으면 체크하세요.")
    missed = sum(st.checkbox(f"{pen.id} · {pen.criticism}", key=f"compare_{journey}_{pen.id}") for pen in pens)
    if pens:
        st.metric("단일 에이전트가 놓친 지적", f"{missed} / {len(pens)}")


def render_app() -> None:
    switch_to = st.session_state.pop("switch_to", None)
    if switch_to:
        st.session_state["journey_selection"] = switch_to
    journey = switch_to or st.session_state.get("journey")
    with st.sidebar:
        st.header("여정")
        all_journeys = ui.journeys()
        choices = ["새 여정"] + all_journeys
        initial = choices.index(journey) if journey in choices else 0
        selected = st.selectbox("여정 선택", choices, index=initial, key="journey_selection")
        if selected == "새 여정":
            journey = None
            st.session_state.journey = None
        else:
            journey = selected
            st.session_state.journey = journey
        test_mode = os.environ.get("GILJABI_REAL_ENGINES_ONLY") != "1" and st.toggle(
            "테스트 모드", key="test_mode", help="별도 연습용 여정에서 가짜 결과를 만듭니다.")
        compare_mode = st.toggle("비교 모드", key="compare_mode", help="단일 에이전트와 길잡이 v2를 나란히 봅니다.")
        if journey and test_mode and ui.exists(journey, "tasks_week1.json"):
            st.caption("원본을 보존하고 별도 연습용 여정에서 백그라운드로 실행합니다.")
            if st.button("연습용 여정에서 가짜 2주 결산"):
                try:
                    practice = ui.practice_journey(journey)
                    ui.stage(practice, "demo", background=True)
                except Exception as exc:
                    st.error(f"테스트 모드 실패: {exc}")
                else:
                    st.session_state.switch_to = practice
                    _jump()
    if not journey:
        style.hero()
        _home()
        return
    style.hero(load_json(journey, "record.json")["goal"])
    _permissions(journey)
    status = ui.stage_status(journey)
    if status and status.get("state") == "running":
        _progress_fragment(journey)
        return
    _error_banner(journey, status)
    cycle2_started = ui.exists(journey, "cycle_state.json")
    if compare_mode and not cycle2_started and ui.exists(journey, "plan_v2.json"):
        _comparison(journey)
        return
    if cycle2_started and not ui.exists(journey, "confirmed_plan_c2.json"):
        if ui.exists(journey, "plan_v2_c2.json"):
            _plan(journey, cycle=2)
        elif ui.exists(journey, "approved_questions_c2.json"):
            if (ui.exists(journey, "research_c2_approved.json") and status and
                    status.get("stage") == "research_c2" and status.get("state") == "done"):
                _launch(journey, "plan_c2")
            elif ui.exists(journey, "research_c2_approved.json"):
                _progress(journey, "plan_c2")
            else:
                _progress(journey, "research_c2")
        else:
            _questions(journey, cycle=2)
    elif ui.exists(journey, "path_history.json"):
        _history(journey)
    elif ui.exists(journey, "tasks_week2.json"):
        _tasks(journey, 2)
    elif ui.exists(journey, "tasks_week1.json"):
        _tasks(journey, 1)
    elif ui.exists(journey, "confirmed_plan.json"):
        _progress(journey)
    elif ui.exists(journey, "plan_v2.json"):
        _plan(journey)
    elif ui.exists(journey, "approved_questions.json"):
        if (ui.exists(journey, "research.json") and status and
                status.get("stage") == "research" and status.get("state") == "done"):
            _launch(journey, "plan")
        elif ui.exists(journey, "research.json"):
            _progress(journey, "plan")
        else:
            _progress(journey, "research")
    elif ui.exists(journey, "footprint.json"):
        _questions(journey)
    else:
        _progress(journey, "footprint")
