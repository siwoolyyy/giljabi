"""Data contracts shared by the pipeline and the UI."""
from __future__ import annotations

from dataclasses import MISSING, asdict, dataclass, fields, is_dataclass
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints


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
        return {"type": type(values[0]).__name__.replace("str", "string"), "enum": values}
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
    result = {"type": "object", "properties": {f.name: _schema(hints[f.name]) for f in fields(contract)},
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
    anonymous_question_draft: str


@dataclass
class ResearchItem(Contract):
    number: int
    content: str
    url: str
    source_type: Literal["후기", "공식", "뉴스", "광고"]
    published_at: str
    quote: str


@dataclass
class ResearchReport(Contract):
    items: list[ResearchItem]
    failure_cases: list[str]
    sample_count: int


@dataclass
class PlanItem(Contract):
    content: str
    evidence_numbers: list[int]
    applied_red_pens: list[int] | None = None


@dataclass
class PlanWeek(Contract):
    week: int
    items: list[PlanItem]


@dataclass
class Plan(Contract):
    version: int
    goal: str
    weeks: list[PlanWeek]


@dataclass
class RedPen(Contract):
    reviewer: str
    target_item: str
    criticism: str
    evidence_numbers: list[int]


@dataclass
class Task(Contract):
    day: str
    work: str
    criterion_type: Literal["count", "test", "upload", "text"]
    criterion_value: str | int
    practice_file: str | None = None


@dataclass
class TaskResult(Contract):
    task_id: str
    completed: bool
    observed_value: str | int | None
    checked_at: str
    test_log: str | None = None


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
