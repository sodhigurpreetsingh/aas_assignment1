"""Stage 5: prerequisite-ordered plans with rubrics and high-load-aware checkpoints."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .common import (
    CATALOGUE_VERSION, FEATURE_VERSION, MODULES, PIPELINE_VERSION, RULE_VERSION,
    QualityError, _parse_window,
)
from .stage4_feature_store import compute_features

def _module_order(gap_skills: set[str]) -> list[str]:
    selected = {
        module_id
        for module_id, module in MODULES.items()
        if module["skills"] & gap_skills
    }
    def include_prerequisites(module_id: str) -> None:
        for prerequisite in MODULES[module_id]["prerequisites"]:
            if prerequisite not in selected:
                selected.add(prerequisite)
                include_prerequisites(prerequisite)
    for module_id in list(selected):
        include_prerequisites(module_id)

    ordered: list[str] = []
    remaining = set(selected)
    while remaining:
        ready = sorted(
            module_id for module_id in remaining
            if set(MODULES[module_id]["prerequisites"]).issubset(ordered)
        )
        if not ready:
            raise QualityError("module_catalogue_prerequisite_cycle")
        ordered.extend(ready)
        remaining.difference_update(ready)
    return ordered


def _capacity_for_day(day: date, base_hours: float, events: list[dict[str, Any]]) -> float:
    for event in events:
        if date.fromisoformat(event["start_date"]) <= day <= date.fromisoformat(event["end_date"]):
            return float(event["weekly_hours"])
    return base_hours


def _checkpoint_date(due: date, windows: list[dict[str, Any]]) -> date:
    """First weekday on/after the due date that is outside every high-load window."""
    day = due
    while day.weekday() >= 5 or any(
        start <= day <= end for start, end in (_parse_window(w) for w in windows)
    ):
        day += timedelta(days=1)
    return day


def _schedule_modules(
    modules: list[str],
    start_date: date,
    base_hours: float,
    events: list[dict[str, Any]],
    high_load_windows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    high_load_windows = high_load_windows or []
    scheduled: list[dict[str, Any]] = []
    day = start_date
    for module_id in modules:
        remaining = float(MODULES[module_id]["hours"])
        module_start = day
        while remaining > 1e-9:
            if day.weekday() < 5:
                weekly_capacity = _capacity_for_day(day, base_hours, events)
                daily_capacity = weekly_capacity / 5
                if daily_capacity > 0:
                    remaining -= daily_capacity
            if remaining > 1e-9:
                day += timedelta(days=1)
        due_date = day
        checkpoint = _checkpoint_date(due_date, high_load_windows)
        scheduled.append({
            "module_id": module_id,
            "title": MODULES[module_id]["title"],
            "prerequisites": MODULES[module_id]["prerequisites"],
            "hours": MODULES[module_id]["hours"],
            "start_date": module_start.isoformat(),
            "due_date": due_date.isoformat(),
            "evaluation": {
                "deliverable": MODULES[module_id]["task"],
                "rubric": [
                    "Technical correctness",
                    "Practical execution",
                    "Reasoning and documentation",
                ],
                "pass_threshold_out_of_5": MODULES[module_id]["threshold"],
                "reviewer": "designated SME; manager confirms completion",
                "human_signoff_required": True,
                "checkpoint_date": checkpoint.isoformat(),
                "checkpoint_moved_for_high_load": checkpoint != due_date,
            },
        })
        day += timedelta(days=1)
    return scheduled


def generate_plan(
    record: dict[str, Any],
    features: dict[str, Any] | None = None,
    events: list[dict[str, Any]] | None = None,
    version: str = "v1",
) -> dict[str, Any]:
    features = features or compute_features(record)
    events = events or []
    gap_skills = set(features["gap_skills"])
    ordered_modules = _module_order(gap_skills)
    start_date = date.fromisoformat(record["as_of"])
    modules = _schedule_modules(
        ordered_modules,
        start_date,
        features["weekly_available_hours"],
        events,
        record["schedule"].get("high_load_windows", []),
    )
    deadline = record.get("assignment", {}).get("delivery_deadline")
    finish_date = date.fromisoformat(modules[-1]["due_date"]) if modules else start_date
    return {
        "employee_id": record["employee_id"],
        "track": record["track"],
        "plan_version": version,
        "pipeline_version": PIPELINE_VERSION,
        "feature_version": FEATURE_VERSION,
        "rule_version": RULE_VERSION,
        "rubric_catalogue_version": CATALOGUE_VERSION,
        "jd_or_brief_version": record["target_role"]["jd_version"],
        "created_as_of": record["as_of"],
        "features": features,
        "modules": modules,
        "assignment_deadline": deadline,
        "deadline_risk": bool(deadline and finish_date > date.fromisoformat(deadline)),
        "human_approval_required": True,
        "employment_decision_use": False,
    }
