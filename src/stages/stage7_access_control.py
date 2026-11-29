"""Stage 7: least-privilege, role-based views of plans and evidence."""

from __future__ import annotations

import hashlib
from typing import Any

ROLE_POLICIES: dict[str, set[str]] = {
    "employee": {"plan", "gap_skills", "schedule_capacity", "adhoc_candidates"},
    "manager": {
        "plan", "features", "schedule_capacity", "high_load_windows", "shift_pattern",
        "adhoc_candidates", "interview_notes", "appraisal_notes",
    },
    "l_and_d_partner": {"plan", "learning_features", "schedule_capacity"},
    "sme_assessor": {"evaluation_tasks"},
}
EVIDENCE_DERIVED_FEATURES = {"feedback_strength_count", "improvement_severity"}
SECTION_SUPERSETS = {"gap_skills": "features", "learning_features": "features", "evaluation_tasks": "plan"}


def build_role_view(
    role: str,
    record: dict[str, Any],
    plan: dict[str, Any],
    adhoc: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return only the sections a role may see; 360 notes are never exposed in plan views."""
    if role not in ROLE_POLICIES:
        raise PermissionError(f"unknown_role:{role}")
    schedule = record["schedule"]
    sections = {
        "plan": {
            "plan_version": plan["plan_version"],
            "deadline_risk": plan["deadline_risk"],
            "modules": plan["modules"],
        },
        "evaluation_tasks": [
            {"title": m["title"], **{k: m["evaluation"][k] for k in (
                "deliverable", "rubric", "pass_threshold_out_of_5", "checkpoint_date")}}
            for m in plan["modules"]
        ],
        "gap_skills": plan["features"]["gap_skills"],
        "features": plan["features"],
        "learning_features": {
            k: v for k, v in plan["features"].items() if k not in EVIDENCE_DERIVED_FEATURES
        },
        "schedule_capacity": {"weekly_hours": schedule["weekly_hours"]},
        "high_load_windows": schedule.get("high_load_windows", []),
        "shift_pattern": schedule.get("shift"),
        "adhoc_candidates": [item for doc in adhoc for item in doc["extracted"]],
        "interview_notes": record.get("interview"),
        "appraisal_notes": record.get("appraisal"),
        "feedback_360_notes": record.get("feedback_360"),
    }
    present = {name for name, value in sections.items() if value not in (None, [], {})}
    allowed = ROLE_POLICIES[role] & present
    subject = record["employee_id"]
    if role == "sme_assessor":
        subject = "PSN-" + hashlib.sha256(subject.encode("utf-8")).hexdigest()[:10]
    return {
        "role": role,
        "subject": subject,
        "visible": {name: sections[name] for name in sorted(allowed)},
        "withheld_sections": sorted(
            name for name in present - allowed
            if SECTION_SUPERSETS.get(name) not in allowed
        ),
    }
