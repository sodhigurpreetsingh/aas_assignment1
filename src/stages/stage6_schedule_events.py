"""Stage 6: validate schedule events and recalculate versioned timelines."""

from __future__ import annotations

from datetime import date
from typing import Any

from .common import QualityError
from .stage5_plan_generation import generate_plan

DEFAULT_EVENT = {
    "event_id": "SCH-2026-001",
    "event_type": "release_crunch",
    "start_date": "2026-11-30",
    "end_date": "2026-12-13",
    "weekly_hours": 1.5,
}




def apply_schedule_event(
    record: dict[str, Any],
    baseline_plan: dict[str, Any],
    event: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    validate_schedule_event(event)
    updated = generate_plan(
        record,
        events=[event],
        version=f"v{int(baseline_plan['plan_version'][1:]) + 1}",
    )
    old_dates = {m["module_id"]: m["due_date"] for m in baseline_plan["modules"]}
    new_dates = {m["module_id"]: m["due_date"] for m in updated["modules"]}
    old_checkpoints = {m["module_id"]: m["evaluation"]["checkpoint_date"] for m in baseline_plan["modules"]}
    new_checkpoints = {m["module_id"]: m["evaluation"]["checkpoint_date"] for m in updated["modules"]}
    diff = {
        "employee_id": record["employee_id"],
        "from_plan_version": baseline_plan["plan_version"],
        "to_plan_version": updated["plan_version"],
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "changed_due_dates": [
            {"module_id": module_id, "before": old_dates[module_id], "after": new_dates[module_id]}
            for module_id in old_dates
            if old_dates[module_id] != new_dates[module_id]
        ],
        "changed_checkpoints": [
            {"module_id": module_id, "before": old_checkpoints[module_id], "after": new_checkpoints[module_id]}
            for module_id in old_checkpoints
            if old_checkpoints[module_id] != new_checkpoints[module_id]
        ],
        "deadline_risk_before": baseline_plan["deadline_risk"],
        "deadline_risk_after": updated["deadline_risk"],
        "prerequisites_preserved": all(
            not module["prerequisites"]
            or all(
                next(m for m in updated["modules"] if m["module_id"] == prereq)["due_date"]
                <= module["start_date"]
                for prereq in module["prerequisites"]
            )
            for module in updated["modules"]
        ),
    }
    return updated, diff


def validate_schedule_event(event: dict[str, Any]) -> None:
    required = ("event_id", "event_type", "start_date", "end_date", "weekly_hours")
    missing = [key for key in required if key not in event]
    if missing:
        raise QualityError(f"schedule_event_missing_fields:{','.join(missing)}")
    try:
        start = date.fromisoformat(event["start_date"])
        end = date.fromisoformat(event["end_date"])
    except (TypeError, ValueError) as exc:
        raise QualityError("schedule_event_invalid_date") from exc
    if end < start:
        raise QualityError("schedule_event_end_before_start")
    hours = event["weekly_hours"]
    if not isinstance(hours, (int, float)) or not 0 < hours <= 40:
        raise QualityError("schedule_event_capacity_out_of_range")
