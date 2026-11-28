"""Prepare blank adult-trial records and summarize actual observations, never infer outcomes."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import mean, stdev
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

ROOT = Path(__file__).resolve().parents[1]
TASKS = ("倾诉", "切换求助", "纠正记录", "保存行动", "打断并恢复")
RATINGS = ("被理解感", "偏好被尊重", "记忆控制感")
SUS_ITEMS = tuple(f"Q{i:02}" for i in range(1, 11))
DIMENSIONS = ("stress", "anxiety", "low_mood")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Task(Strict):
    result: Literal["independent", "assisted", "failed"] | None = None
    duration_seconds: float | None = Field(None, ge=0, le=86400, allow_inf_nan=False)
    failure_reason: str | None = Field(None, max_length=500)


class PairedRecord(Strict):
    timestamp: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=64)
    dimension: Literal["stress", "anxiety", "low_mood"]
    pre_fusion_system_score: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    self_report_score: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)


class Participant(Strict):
    id: str = Field(pattern=r"^P[0-9]{2,3}$")
    invited: bool = True
    adult_confirmed: bool = False
    consent: bool = False
    allow_cloud_processing: bool = False
    retain_conversation: bool = False
    visited: bool = False
    withdrawn: bool = False
    first_visit_date: str | None = Field(None, max_length=32)
    version_batch: str | None = Field(None, max_length=64)
    interview_quote: str | None = Field(None, max_length=2000)
    need_category: str | None = Field(None, max_length=100)
    feature: str | None = Field(None, max_length=100)
    verification_note: str | None = Field(None, max_length=1000)
    tasks: dict[str, Task] = Field(
        default_factory=lambda: {name: Task() for name in TASKS}
    )
    ratings: dict[str, StrictInt | None] = Field(
        default_factory=lambda: {name: None for name in RATINGS}
    )
    sus: dict[str, StrictInt | None] = Field(
        default_factory=lambda: {name: None for name in SUS_ITEMS}
    )
    negative_feedback: str | None = Field(None, max_length=2000)
    return_invited: bool = False
    returned: bool = False
    day7_due: bool = False
    day7_returned: bool = False
    day14_due: bool = False
    day14_returned: bool = False
    action_count: int | None = Field(None, ge=0, strict=True)
    action_helpful: int | None = Field(None, ge=0, strict=True)
    action_unhelpful: int | None = Field(None, ge=0, strict=True)
    route_counts: dict[Literal["local", "cloud"], int] = Field(
        default_factory=lambda: {"local": 0, "cloud": 0}
    )
    paired_records: list[PairedRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self):
        if set(self.tasks) != set(TASKS) or set(self.ratings) != set(RATINGS):
            raise ValueError(
                "Keep the same task and rating questions for every participant"
            )
        if set(self.sus) != set(SUS_ITEMS):
            raise ValueError("SUS must contain Q01..Q10")
        if any(
            value is not None and (type(value) is not int or not 1 <= value <= 5)
            for value in self.ratings.values()
        ):
            raise ValueError("Ratings must be integers 1..5 or null")
        if any(
            value is not None and (type(value) is not int or not 1 <= value <= 5)
            for value in self.sus.values()
        ):
            raise ValueError("SUS items must be integers 1..5 or null")
        if (self.visited or self.interview_quote) and not (
            self.adult_confirmed and self.consent
        ):
            raise ValueError(
                "Record participation only after adult confirmation and consent"
            )
        if self.returned and not (self.visited and self.return_invited):
            raise ValueError(
                "A recorded return requires an initial visit and return invitation"
            )
        if self.day7_returned and not (self.visited and self.day7_due):
            raise ValueError("Day 7 return requires initial visit and day7_due")
        if self.day14_returned and not (self.visited and self.day14_due):
            raise ValueError("Day 14 return requires initial visit and day14_due")
        observed = (
            any(v.result is not None for v in self.tasks.values())
            or any(v is not None for v in self.ratings.values())
            or any(v is not None for v in self.sus.values())
            or bool(self.paired_records)
        )
        if observed and not self.visited:
            raise ValueError("Do not fill outcomes for people who have not visited")
        if self.action_helpful is not None or self.action_unhelpful is not None:
            if (
                self.action_count is None
                or (self.action_helpful or 0) + (self.action_unhelpful or 0)
                > self.action_count
            ):
                raise ValueError("Action feedback cannot exceed recorded actions")
        return self


class Study(Strict):
    schema_version: Literal[1, 2] = 2
    synthetic: Literal[False] = False
    version: str = Field(min_length=1, max_length=100)
    participants: list[Participant]

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [p.id for p in self.participants]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate participant IDs")
        return self


class RehearsalStudy(Strict):
    """Explicit synthetic rehearsal archive; never mixed with real participant records."""

    schema_version: Literal[2] = 2
    synthetic: Literal[True] = True
    version: str = Field(min_length=1, max_length=100)
    participants: list[Participant]

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [p.id for p in self.participants]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate participant IDs")
        return self


def compute_sus_score(sus: dict[str, int | None]) -> float | None:
    """Standard 10-item SUS score (0..100). Returns None if any item is missing."""
    if any(sus.get(item) is None for item in SUS_ITEMS):
        return None
    total = 0
    for idx, item in enumerate(SUS_ITEMS, start=1):
        val = sus[item]
        assert val is not None
        total += (val - 1) if idx % 2 == 1 else (5 - val)
    return round(total * 2.5, 2)


def summarize(study: Study | RehearsalStudy):
    actual = [p for p in study.participants if p.visited]
    sus_scores = []
    sus_incomplete = 0
    for p in actual:
        score = compute_sus_score(p.sus)
        if score is not None:
            sus_scores.append(score)
        elif any(v is not None for v in p.sus.values()):
            sus_incomplete += 1

    d7_due = sum(p.day7_due for p in actual)
    d7_ret = sum(p.day7_returned for p in actual)
    d14_due = sum(p.day14_due for p in actual)
    d14_ret = sum(p.day14_returned for p in actual)

    paired_errors: dict[str, list[float]] = defaultdict(list)
    paired_biases: dict[str, list[float]] = defaultdict(list)
    for p in actual:
        for rec in p.paired_records:
            err = rec.pre_fusion_system_score - rec.self_report_score
            paired_errors[rec.dimension].append(abs(err))
            paired_biases[rec.dimension].append(err)

    result = {
        "schema_version": study.schema_version,
        "version": study.version,
        "synthetic": bool(study.synthetic),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "invited": sum(p.invited for p in study.participants),
        "visited": len(actual),
        "withdrawn": sum(p.withdrawn for p in study.participants),
        "interviewed": sum(bool(p.interview_quote) for p in study.participants),
        "return_invited": sum(p.return_invited for p in actual),
        "returned": sum(p.returned for p in actual),
        "retention": {
            "day7": {
                "numerator": d7_ret,
                "denominator": d7_due,
                "rate": round(d7_ret / d7_due, 4) if d7_due else None,
                "window": "first_visit + 7d",
            },
            "day14": {
                "numerator": d14_ret,
                "denominator": d14_due,
                "rate": round(d14_ret / d14_due, 4) if d14_due else None,
                "window": "first_visit + 14d",
            },
        },
        "sus": {
            "complete_n": len(sus_scores),
            "incomplete_excluded": sus_incomplete,
            "missing_n": len(actual) - len(sus_scores),
            "mean": round(mean(sus_scores), 2) if sus_scores else None,
            "sd": round(stdev(sus_scores), 2) if len(sus_scores) >= 2 else None,
        },
        "paired_error": {
            dim: {
                "n": len(paired_errors[dim]),
                "mae": round(mean(paired_errors[dim]), 4)
                if paired_errors[dim]
                else None,
                "mean_bias": round(mean(paired_biases[dim]), 4)
                if paired_biases[dim]
                else None,
            }
            for dim in DIMENSIONS
        },
        "route_counts": {
            "local": sum(p.route_counts.get("local", 0) for p in actual),
            "cloud": sum(p.route_counts.get("cloud", 0) for p in actual),
        },
        "negative_feedback_count": sum(bool(p.negative_feedback) for p in actual),
        "tasks": {},
        "ratings": {},
        "limits": "Prototype usability and subjective experience only; no clinical efficacy or causal improvement claim.",
    }
    for name in TASKS:
        data = [p.tasks[name] for p in actual]
        attempted = [t for t in data if t.result is not None]
        durations = [
            t.duration_seconds for t in attempted if t.duration_seconds is not None
        ]
        result["tasks"][name] = {
            "attempted": len(attempted),
            "missing": len(data) - len(attempted),
            **{
                state: sum(t.result == state for t in attempted)
                for state in ("independent", "assisted", "failed")
            },
            "duration_n": len(durations),
            "mean_seconds": round(sum(durations) / len(durations), 2)
            if durations
            else None,
        }
    for name in RATINGS:
        values = [p.ratings[name] for p in actual if p.ratings[name] is not None]
        result["ratings"][name] = {
            "n": len(values),
            "missing": len(actual) - len(values),
            "mean": round(sum(values) / len(values), 2) if values else None,
            "low_1_or_2": sum(v <= 2 for v in values),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "summarize", "rehearse"])
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--version", default="companion-2026-11-28")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    target = args.file.resolve()
    if args.command in {"prepare", "summarize"}:
        if (ROOT / "private" / "trials").resolve() not in target.parents:
            parser.error("Raw observations must stay under private/trials")
    if args.command == "prepare":
        if not 8 <= args.count <= 30:
            parser.error("This protocol supports 8..30 invited adult participants")
        target.parent.mkdir(parents=True, exist_ok=True)
        study = Study(
            version=args.version,
            participants=[Participant(id=f"P{i:02}") for i in range(1, args.count + 1)],
        )
        with target.open("x", encoding="utf-8") as stream:
            stream.write(study.model_dump_json(indent=2))
        print(
            f"Blank records created: {target}; no participant results have been entered."
        )
    elif args.command == "rehearse":
        if (ROOT / "private" / "trials").resolve() in target.parents:
            parser.error("Rehearsal must not read from private/trials")
        result = summarize(
            RehearsalStudy.model_validate_json(target.read_text(encoding="utf-8"))
        )
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        result = summarize(
            Study.model_validate_json(target.read_text(encoding="utf-8"))
        )
        if not args.output:
            parser.error("Specify a new --output JSON file for the aggregate report")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
        print(f"Actual visits: {result['visited']}; aggregate report: {args.output}")


if __name__ == "__main__":
    main()
