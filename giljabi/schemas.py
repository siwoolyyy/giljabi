"""Data contracts shared by the pipeline and the UI."""
from __future__ import annotations

from dataclasses import MISSING, asdict, dataclass, field, fields, is_dataclass
import re
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

_EVIDENCE_REF = re.compile(r"^[FR][1-9][0-9]*$")
_RED_PEN_ID = re.compile(r"^[PE][1-9][0-9]*$")


def _check_evidence_refs(refs: list[str]) -> None:
    if any(not isinstance(ref, str) or not _EVIDENCE_REF.fullmatch(ref) for ref in refs):
        raise ValueError("Evidence references must be F1, R2, etc.")


class Contract:
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]):
        if not isinstance(value, dict):
            raise TypeError(f"{cls.__name__} expects an object")
        hints = get_type_hints(cls)
        return cls(**{
            field.name: _decode(hints[field.name], value[field.name])
            for field in fields(cls) if field.name in value
        })

    @classmethod
    def json_schema(cls) -> dict[str, Any]:
        return json_schema(cls)


def _decode(annotation: Any, value: Any) -> Any:
    origin = get_origin(annotation)
    if origin is list:
        return [_decode(get_args(annotation)[0], item) for item in value]
    if origin is dict:
        key_type, value_type = get_args(annotation)
        return {_decode(key_type, key): _decode(value_type, item) for key, item in value.items()}
    if origin in (Union, __import__("types").UnionType):
        if value is None:
            return None
        for option in get_args(annotation):
            if option is not type(None):
                return _decode(option, value)
    if isinstance(annotation, type) and is_dataclass(annotation):
        return annotation.from_dict(value)
    return value


def _schema(annotation: Any) -> dict[str, Any]:
    if annotation is type(None):
        return {"type": "null"}
    origin = get_origin(annotation)
    if origin is list:
        return {"type": "array", "items": _schema(get_args(annotation)[0])}
    if origin is dict:
        return {"type": "object", "additionalProperties": _schema(get_args(annotation)[1])}
    if origin is Literal:
        values = list(get_args(annotation))
        return {"type": _schema(type(values[0]))["type"], "enum": values}
    if origin in (Union, __import__("types").UnionType):
        return {"anyOf": [_schema(arg) for arg in get_args(annotation)]}
    if isinstance(annotation, type) and is_dataclass(annotation):
        return json_schema(annotation)
    return {"type": {str: "string", int: "integer", float: "number", bool: "boolean"}.get(annotation, "string")}


def json_schema(contract: type) -> dict[str, Any]:
    """Return a plain JSON Schema for a contract, including nested records."""
    if not is_dataclass(contract):
        raise TypeError("Expected a dataclass")
    hints = get_type_hints(contract)
    properties = {f.name: _schema(hints[f.name]) for f in fields(contract)}
    if "evidence_refs" in properties:
        properties["evidence_refs"]["items"]["pattern"] = r"^[FR][1-9][0-9]*$"
    if contract.__name__ == "PlanItem":
        for option in properties["applied_red_pens"]["anyOf"]:
            if option.get("type") == "array":
                option["items"]["pattern"] = r"^[PE][1-9][0-9]*$"
    if contract.__name__ == "RedPen":
        properties["id"]["pattern"] = r"^[PE][1-9][0-9]*$"
    if contract.__name__ == "RedPenReport":
        properties["items"]["maxItems"] = 3
    result = {"type": "object", "properties": properties,
              "additionalProperties": False}
    required = [f.name for f in fields(contract) if f.default is MISSING and f.default_factory is MISSING]
    if required:
        result["required"] = required
    return result


@dataclass
class Journey(Contract):
    goal: str
    initial_answers: dict[str, str]


@dataclass
class ConditionCheck(Contract):
    date: str
    mood: str
    note: str = ""


@dataclass
class FootprintItem(Contract):
    number: int
    content: str
    evidence_dates: list[str]


@dataclass
class FootprintReport(Contract):
    items: list[FootprintItem]
    anonymous_question_draft: list[str]
    omitted_information: list[str]


@dataclass
class ResearchItem(Contract):
    number: int
    content: str
    url: str
    source_type: Literal["후기", "공식", "뉴스", "광고"]
    published_at: str
    quote: str


@dataclass
class FailureCase(Contract):
    content: str
    evidence_refs: list[str]

    def __post_init__(self):
        _check_evidence_refs(self.evidence_refs)


@dataclass
class ResearchReport(Contract):
    items: list[ResearchItem]
    failure_cases: list[FailureCase]
    sample_count: int


@dataclass
class PlanItem(Contract):
    id: str
    content: str
    evidence_refs: list[str]
    applied_red_pens: list[str] | None = None

    def __post_init__(self):
        _check_evidence_refs(self.evidence_refs)
        if self.applied_red_pens is not None and any(
            not isinstance(ref, str) or not _RED_PEN_ID.fullmatch(ref)
            for ref in self.applied_red_pens
        ):
            raise ValueError("Applied red pens must be P1, E2, etc.")


@dataclass
class PlanWeek(Contract):
    week: int
    items: list[PlanItem]


@dataclass
class Plan(Contract):
    version: int
    goal: str
    weeks: list[PlanWeek]
    source_reports: dict[str, str] = field(default_factory=dict)


@dataclass
class RedPen(Contract):
    id: str
    reviewer: Literal["현실 검토자", "경험 검토자"]
    target_item_id: str
    criticism: str
    evidence_refs: list[str]

    def __post_init__(self):
        _check_evidence_refs(self.evidence_refs)
        prefix = {"현실 검토자": "P", "경험 검토자": "E"}.get(self.reviewer)
        if prefix is None or not self.id.startswith(prefix) or not _RED_PEN_ID.fullmatch(self.id):
            raise ValueError("Red pen ID must match reviewer: P1 or E1")


@dataclass
class RedPenReport(Contract):
    items: list[RedPen]
    source_reports: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if len(self.items) > 3:
            raise ValueError("At most three red pens are allowed")
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Red pen IDs must be unique")


@dataclass
class Task(Contract):
    id: str
    week: int
    day: str
    work: str
    criterion_type: Literal["count", "test", "upload", "text"]
    criterion_value: str | int
    practice_file: str | None = None
    test_file: str | None = None


ADJUSTMENT_STRATEGIES = ("재도전", "당기기", "분량 줄이기")


@dataclass
class Adjustment(Contract):
    """Why a task changed; `based_on` must be a fact computed from last week's results."""
    task_id: str
    strategy: Literal["재도전", "당기기", "분량 줄이기"]
    based_on: str
    reason: str


@dataclass
class TaskSheet(Contract):
    week: int
    tasks: list[Task]
    adjustments: list[Adjustment] = field(default_factory=list)


@dataclass
class TaskResult(Contract):
    task_id: str
    completed: bool
    observed_value: str | int | None
    checked_at: str
    test_log: str | None = None
    skipped_count: int = 0


@dataclass
class WeekSummary(Contract):
    week: int
    task_results: list[TaskResult]
    completed_count: int
    passed_test_count: int
    adjustment_notes: list[str]


@dataclass
class PathEntry(Contract):
    period: str
    goal: str
    marker: Literal["●", "◐", "✕"]
    completed_tasks: int
    passed_tests: int
