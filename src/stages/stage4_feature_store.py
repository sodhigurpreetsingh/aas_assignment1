"""Stage 4: shared offline/online feature transform and feature metadata."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .common import HIGH_LOAD_HORIZON_DAYS, QualityError, _norm, _parse_window, _walk_values

FORBIDDEN_OUTCOME_KEYS = {
    "future_promotion_outcome",
    "promotion_result",
    "post_training_score",
    "post_training_outcome",
    "future_poc_outcome",
}

FEATURE_METADATA = {
    "skill_gap_count": {
        "sources": ["current_skills", "target_role.required_skills", "current_role.competency_matrix", "target_role.competency_matrix"],
        "formula": "count of missing target skills plus promotion competencies below target level",
        "safeguard": "Only evidence available as of the input snapshot is used.",
    },
    "skill_gap_ratio": {
        "sources": ["current_skills", "target_role.required_skills"],
        "formula": "skill_gap_count / max(1, count(target required skills))",
        "safeguard": "Identical pure transform is used for batch and online retrieval.",
    },
    "profile_role_match_ratio": {
        "sources": ["resume_skills", "current_skills", "project_history.skills", "target_role.required_skills"],
        "formula": "observed target skills / max(1, count(target required skills))",
        "safeguard": "Only evidence present at the snapshot cutoff is considered.",
    },
    "feedback_strength_count": {
        "sources": ["interview.strengths", "appraisal.strengths", "feedback_360.strengths"],
        "formula": "count of recorded positive evidence items",
        "safeguard": "Feedback is evidence for coaching only; never an automated employment decision.",
    },
    "improvement_severity": {
        "sources": ["interview.severity", "appraisal.severity", "feedback_360.severity"],
        "formula": "highest explicitly recorded development severity on a 1-3 scale; 0 when absent",
        "safeguard": "Human-authored ratings only; no sentiment inference or protected-attribute proxy.",
    },
    "unsaid_responsibility_delta": {
        "sources": ["week1_unsaid_skills"],
        "formula": "count of documented informal responsibilities absent from current skills",
        "safeguard": "Unsaid notes retain provenance and require manager/employee confirmation.",
    },
    "promotion_readiness_gap": {
        "sources": ["track", "skill_gap_ratio", "target_role.competency_matrix"],
        "formula": "skill_gap_ratio against the versioned target competency matrix for promotion; null otherwise",
        "safeguard": "Development signal only; never a promotion decision or readiness verdict.",
    },
    "stack_delta_count": {
        "sources": ["track", "current_skills", "target_role.required_skills"],
        "formula": "count of target stack skills absent from current skills for stack shifts",
        "safeguard": "Temporary assignment needs are separated from permanent role assessment.",
    },
    "ramp_up_urgency_days": {
        "sources": ["assignment.delivery_deadline", "as_of"],
        "formula": "non-negative days between snapshot and assignment deadline",
        "safeguard": "A planning signal only; urgency never lowers evaluation thresholds.",
    },
    "weekly_available_hours": {
        "sources": ["schedule.weekly_hours"],
        "formula": "validated employee-declared/approved weekly learning capacity",
        "safeguard": "Affects dates only, not skill scores, plan eligibility, or evaluation bar.",
    },
    "upcoming_high_load_windows": {
        "sources": ["schedule.high_load_windows", "as_of"],
        "formula": f"count of release/audit/travel/PoC-demo windows overlapping the next {HIGH_LOAD_HORIZON_DAYS} days",
        "safeguard": "Calendar titles are never ingested; only window type and dates. Affects scheduling only.",
    },
    "upcoming_high_load_days": {
        "sources": ["schedule.high_load_windows", "as_of"],
        "formula": f"weekdays inside high-load windows within the next {HIGH_LOAD_HORIZON_DAYS} days",
        "safeguard": "Used to move evaluation checkpoints, never to lower skill scores or thresholds.",
    },
}



def _assert_no_outcome_leakage(record: dict[str, Any]) -> None:
    leaking = sorted(
        key for key, _ in _walk_values(record)
        if key.lower() in FORBIDDEN_OUTCOME_KEYS
    )
    if leaking:
        raise QualityError(f"outcome_leakage_rejected:{','.join(leaking)}")



def compute_features(record: dict[str, Any]) -> dict[str, Any]:
    """Shared offline/online transform; intentionally reads only permitted evidence."""
    _assert_no_outcome_leakage(record)
    required = {_norm(s) for s in record["target_role"]["required_skills"]}
    observed_skills = list(record["current_skills"])
    observed_skills.extend(record.get("resume_skills", []))
    for project in record.get("project_history", []):
        observed_skills.extend(project.get("skills", []))
    current = {_norm(s) for s in observed_skills}
    gaps = required - current
    promotion_gap_ratio = None
    if record["track"] == "promotion":
        current_levels = {
            _norm(item["skill"]): item["level"]
            for item in record["current_role"]["competency_matrix"]
        }
        target_matrix = record["target_role"]["competency_matrix"]
        matrix_gaps = {
            _norm(item["skill"])
            for item in target_matrix
            if current_levels.get(_norm(item["skill"]), 0) < item["target_level"]
        }
        gaps.update(matrix_gaps)
        promotion_gap_ratio = round(len(matrix_gaps) / max(1, len(target_matrix)), 3)
    evidence_groups = [
        record.get("interview", {}),
        record.get("appraisal", {}),
        record.get("feedback_360", {}),
    ]
    strengths = {
        str(item).strip().lower()
        for group in evidence_groups for item in group.get("strengths", [])
    }
    improvement_severity = max(
        (group.get("severity", 0) for group in evidence_groups),
        default=0,
    )
    unsaid = {_norm(item) for item in record.get("week1_unsaid_skills", [])}
    track = record["track"]
    assignment = record.get("assignment", {})
    deadline = assignment.get("delivery_deadline")
    urgency_days = None
    if deadline:
        urgency_days = max(0, (date.fromisoformat(deadline) - date.fromisoformat(record["as_of"])).days)
    as_of = date.fromisoformat(record["as_of"])
    horizon_end = as_of + timedelta(days=HIGH_LOAD_HORIZON_DAYS - 1)
    upcoming_windows = 0
    high_load_days: set[date] = set()
    for window in record["schedule"].get("high_load_windows", []):
        start, end = _parse_window(window)
        if end < as_of or start > horizon_end:
            continue
        upcoming_windows += 1
        day = max(start, as_of)
        while day <= min(end, horizon_end):
            if day.weekday() < 5:
                high_load_days.add(day)
            day += timedelta(days=1)
    return {
        "employee_id": record["employee_id"],
        "track": track,
        "skill_gap_count": len(gaps),
        "skill_gap_ratio": round(len(gaps) / max(1, len(required)), 3),
        "profile_role_match_ratio": round(len(required & current) / max(1, len(required)), 3),
        "gap_skills": sorted(gaps),
        "feedback_strength_count": len(strengths),
        "improvement_severity": improvement_severity,
        "unsaid_responsibility_delta": len(unsaid - current),
        "promotion_readiness_gap": promotion_gap_ratio,
        "stack_delta_count": len(gaps) if track == "work_stack_shift" else 0,
        "ramp_up_urgency_days": urgency_days,
        "weekly_available_hours": float(record["schedule"]["weekly_hours"]),
        "upcoming_high_load_windows": upcoming_windows,
        "upcoming_high_load_days": len(high_load_days),
    }
