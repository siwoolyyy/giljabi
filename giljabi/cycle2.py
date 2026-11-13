"""Second-cycle research and independently reviewed plan stages.

The wrap-up's frozen c2 reports remain untouched because next_plan already cites
them. Fresh human-approved research gets its own snapshot for the new review.
"""
from __future__ import annotations

from copy import deepcopy

from . import mock_data, pipeline
from .jobs import register_stage
from .schemas import FootprintReport, Plan, RedPenReport, ResearchReport
from .store import load_json, save_json


SOURCES = {"footprint": "footprint_c2.json", "research": "research_c2_approved.json"}


def _fallback(value: dict) -> dict:
    result = deepcopy(value)
    if "weeks" in result:
        for week in result["weeks"]:
            week["week"] += 2
    return result


@register_stage("research_c2")
def research_c2(journey: str, progress=lambda _: None) -> None:
    progress("다음 2주 승인 질문 조사 중")
    approved = load_json(journey, "approved_questions_c2.json")
    if not isinstance(approved, list) or not approved or any(
        not isinstance(question, str) or not question.strip() for question in approved
    ):
        raise ValueError("사람이 승인한 다음 2주 질문이 필요합니다")
    raw, urls = pipeline._invoke(journey, "research", [], ResearchReport.json_schema(),
                                 mock_data.RESEARCH, web=True, user="\n".join(approved))
    report, discarded = pipeline._validate_research(raw, urls)
    save_json(journey, SOURCES["research"], report)
    pipeline._discard(journey, "research_c2", discarded)


@register_stage("plan_c2")
def plan_c2(journey: str, progress=lambda _: None) -> None:
    footprint = load_json(journey, SOURCES["footprint"], FootprintReport)
    research = load_json(journey, SOURCES["research"], ResearchReport)
    allowed_f = {f"F{item.number}" for item in footprint.items}
    allowed_r = {f"R{item.number}" for item in research.items}
    allowed = allowed_f | allowed_r
    next_goal = load_json(journey, "next_plan.json")["goal"]
    progress("다음 2주 계획 v1 작성 중")
    v1_fallback = _fallback(mock_data.V1)
    v1_fallback["goal"] = next_goal
    raw, _ = pipeline._invoke(journey, "guide_v1", list(SOURCES.values()),
                              Plan.json_schema(), v1_fallback,
                              user="지난 2주 결과를 반영해 3·4주 계획을 작성하라.")
    v1, discarded = pipeline._validate_plan(raw, allowed, 1)
    v1.source_reports = SOURCES.copy()
    save_json(journey, "plan_v1_c2.json", v1)
    pipeline._discard(journey, "plan_v1_c2", discarded)

    targets = {item.id for week in v1.weeks for item in week.items}
    progress("다음 2주 독립 검토 중")
    practical_raw, _ = pipeline._invoke(journey, "practical",
        [SOURCES["footprint"], "plan_v1_c2.json"], RedPenReport.json_schema(), mock_data.PENS_P)
    experience_raw, _ = pipeline._invoke(journey, "experience",
        [SOURCES["research"], "plan_v1_c2.json"], RedPenReport.json_schema(), mock_data.PENS_E)
    practical, p_discard = pipeline._validate_pens(practical_raw, "현실 검토자", allowed_f, targets)
    experience, e_discard = pipeline._validate_pens(experience_raw, "경험 검토자", allowed_r, targets)
    practical.source_reports = {"footprint": SOURCES["footprint"]}
    experience.source_reports = {"research": SOURCES["research"]}
    save_json(journey, "red_pen_practical_c2.json", practical)
    save_json(journey, "red_pen_experience_c2.json", experience)
    pipeline._discard(journey, "red_pen_practical_c2", p_discard)
    pipeline._discard(journey, "red_pen_experience_c2", e_discard)

    progress("다음 2주 계획 v2 작성 중")
    v2_fallback = _fallback(mock_data.V2)
    v2_fallback["goal"] = next_goal
    raw, _ = pipeline._invoke(journey, "guide_v2", ["plan_v1_c2.json",
        "red_pen_practical_c2.json", "red_pen_experience_c2.json"],
        Plan.json_schema(), v2_fallback,
        user="3·4주 계획의 두 검토자 빨간펜을 반영하라.")
    v2, discarded = pipeline._validate_plan(raw, allowed, 2)
    v2.source_reports = SOURCES.copy()
    valid_pens = {pen.id for pen in practical.items + experience.items}
    for week in v2.weeks:
        for item in week.items:
            original = item.applied_red_pens or []
            item.applied_red_pens = [pen for pen in original if pen in valid_pens]
            discarded.extend({"item": item.id, "reason": "존재하지 않는 빨간펜", "reference": pen}
                             for pen in original if pen not in valid_pens)
    save_json(journey, "plan_v2_c2.json", v2)
    pipeline._discard(journey, "plan_v2_c2", discarded)
