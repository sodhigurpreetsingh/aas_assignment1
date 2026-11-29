"""Stage 2: schema, version, privacy and conflict checks with quarantine routing."""

from __future__ import annotations

import re
from copy import deepcopy
from datetime import date
from typing import Any

from .common import (
    ADHOC_DOC_TYPES, APPROVED_CATALOGUE_VERSIONS, APPROVED_VERSIONS,
    HIGH_LOAD_WINDOW_TYPES, TRACKS, _parse_window,
)

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d ()-]{8,}\d)(?!\w)")


def _contains_pii(value: Any) -> bool:
    if isinstance(value, str):
        if EMAIL_RE.search(value):
            return True
        return any(
            10 <= len(re.sub(r"\D", "", match.group())) <= 15
            for match in PHONE_RE.finditer(value)
        )
    if isinstance(value, dict):
        return any(_contains_pii(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_pii(item) for item in value)
    return False


def _mask_pii(value: Any) -> Any:
    if isinstance(value, str):
        value = EMAIL_RE.sub("[REDACTED_EMAIL]", value)
        return PHONE_RE.sub(
            lambda match: (
                "[REDACTED_PHONE]"
                if 10 <= len(re.sub(r"\D", "", match.group())) <= 15
                else match.group()
            ),
            value,
        )
    if isinstance(value, dict):
        return {key: _mask_pii(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_mask_pii(item) for item in value]
    return value



def _validate_high_load_windows(windows: Any) -> list[str]:
    if not isinstance(windows, list):
        return ["high_load_windows_must_be_list"]
    for window in windows:
        if not isinstance(window, dict) or window.get("window_type") not in HIGH_LOAD_WINDOW_TYPES:
            return ["invalid_high_load_window_type"]
        try:
            start, end = _parse_window(window)
        except (KeyError, TypeError, ValueError):
            return ["invalid_high_load_window_dates"]
        if end < start:
            return ["high_load_window_end_before_start"]
    return []


def _validate_adhoc_documents(documents: Any, as_of: date | None) -> list[str]:
    if not isinstance(documents, list):
        return ["adhoc_documents_must_be_list"]
    failures: list[str] = []
    for doc in documents:
        if not isinstance(doc, dict) or not all(
            doc.get(key) for key in ("doc_id", "doc_type", "source", "version", "captured_at", "text")
        ):
            failures.append("adhoc_document_missing_provenance")
            continue
        if doc["doc_type"] not in ADHOC_DOC_TYPES:
            failures.append("adhoc_document_unsupported_type")
        try:
            captured = date.fromisoformat(doc["captured_at"])
        except (TypeError, ValueError):
            failures.append("adhoc_document_invalid_date")
            continue
        if as_of and captured > as_of:
            failures.append("adhoc_document_after_snapshot_cutoff")
    return failures


def validate_record(record: dict[str, Any]) -> list[str]:
    """Return all validation failures; invalid records must be quarantined."""
    failures: list[str] = []
    for key in ("employee_id", "track", "as_of", "current_skills", "target_role", "schedule"):
        if key not in record:
            failures.append(f"missing_required_field:{key}")
    if record.get("track") not in TRACKS:
        failures.append("invalid_track")
    if not isinstance(record.get("current_skills"), list):
        failures.append("current_skills_must_be_list")
    role = record.get("target_role")
    if not isinstance(role, dict):
        failures.append("target_role_must_be_object")
    else:
        if not role.get("jd_version"):
            failures.append("missing_jd_or_brief_version")
        elif role["jd_version"] not in APPROVED_VERSIONS:
            failures.append("unrecognized_or_outdated_jd_or_brief_version")
        if not isinstance(role.get("required_skills"), list) or not role.get("required_skills"):
            failures.append("missing_required_skills")
    if record.get("track") == "promotion":
        current_role = record.get("current_role")
        if not isinstance(current_role, dict):
            failures.append("missing_current_role")
        else:
            if current_role.get("jd_version") not in APPROVED_VERSIONS:
                failures.append("missing_or_unapproved_current_role_version")
            if not isinstance(current_role.get("required_skills"), list) or not current_role.get("required_skills"):
                failures.append("missing_current_role_skills")
            if not isinstance(current_role.get("competency_matrix"), list) or not current_role.get("competency_matrix"):
                failures.append("missing_current_competency_matrix")
        target_matrix = role.get("competency_matrix", []) if isinstance(role, dict) else []
        if not isinstance(target_matrix, list) or not target_matrix:
            failures.append("missing_target_competency_matrix")
        else:
            for item in target_matrix:
                if (
                    not isinstance(item, dict)
                    or not isinstance(item.get("skill"), str)
                    or not isinstance(item.get("target_level"), int)
                    or not 1 <= item["target_level"] <= 5
                ):
                    failures.append("invalid_target_competency_matrix")
                    break
        if isinstance(current_role, dict):
            current_matrix = current_role.get("competency_matrix", [])
            if isinstance(current_matrix, list):
                for item in current_matrix:
                    if (
                        not isinstance(item, dict)
                        or not isinstance(item.get("skill"), str)
                        or not isinstance(item.get("level"), int)
                        or not 1 <= item["level"] <= 5
                    ):
                        failures.append("invalid_current_competency_matrix")
                        break
    schedule = record.get("schedule")
    if not isinstance(schedule, dict) or not isinstance(schedule.get("weekly_hours"), (int, float)):
        failures.append("missing_or_invalid_schedule_capacity")
    elif schedule["weekly_hours"] <= 0 or schedule["weekly_hours"] > 40:
        failures.append("schedule_capacity_out_of_range")
    if isinstance(schedule, dict):
        failures.extend(_validate_high_load_windows(schedule.get("high_load_windows", [])))
    catalogue_version = record.get("rubric_catalogue_version")
    if not catalogue_version:
        failures.append("missing_rubric_catalogue_version")
    elif catalogue_version not in APPROVED_CATALOGUE_VERSIONS:
        failures.append("outdated_rubric_catalogue_version")
    try:
        as_of = date.fromisoformat(record.get("as_of", ""))
    except (TypeError, ValueError):
        as_of = None
        failures.append("invalid_as_of_date")
    failures.extend(_validate_adhoc_documents(record.get("adhoc_documents", []), as_of))
    if _contains_pii(record):
        failures.append("pii_detected_quarantine")
    if record.get("evidence_conflicts"):
        failures.append("conflicting_evidence_quarantine")
    for group_name in ("interview", "appraisal", "feedback_360"):
        group = record.get(group_name, {})
        severity = group.get("severity") if isinstance(group, dict) else None
        if severity is not None and (not isinstance(severity, int) or severity < 1 or severity > 3):
            failures.append(f"invalid_{group_name}_severity")
    return failures


# Reason-code prefix -> (owner who must fix it, what they need to do).
REVIEW_ROUTES = [
    ("pii_detected", "privacy_steward", "Remove personal contact data from free text, then resubmit."),
    ("conflicting_evidence", "hiring_or_reporting_manager", "Reconcile the contradictory evidence with the assessor."),
    ("missing_jd_or_brief_version", "role_owner_hrbp", "Link the record to an approved, versioned JD or brief."),
    ("unrecognized_or_outdated_jd", "role_owner_hrbp", "Link the record to an approved, versioned JD or brief."),
    ("missing_or_unapproved_current_role", "role_owner_hrbp", "Link the current role to an approved JD version."),
    ("missing_rubric_catalogue", "l_and_d_partner", "Re-link the record to the current rubric catalogue."),
    ("outdated_rubric_catalogue", "l_and_d_partner", "Re-link the record to the current rubric catalogue."),
    ("missing_or_invalid_schedule", "workforce_management", "Restore the HRMS schedule feed for this employee."),
    ("schedule_capacity", "workforce_management", "Correct the approved weekly learning capacity."),
    ("high_load_window", "workforce_management", "Correct the calendar window feed."),
    ("invalid_high_load", "workforce_management", "Correct the calendar window feed."),
    ("adhoc_document", "data_steward", "Fix document provenance or capture date and re-ingest."),
]
FALLBACK_BY_TRACK = {
    "onboarding": "Standard company induction only; no personalised plan until the record is fixed.",
    "promotion": "Existing development plan stays unchanged; nothing is sent to the promotion committee.",
    "work_stack_shift": "PoC manager is notified; current plan stays unchanged until the brief is fixed.",
}


def route_quarantine(record: dict[str, Any], failures: list[str]) -> dict[str, Any]:
    """Decide who reviews a rejected record and what safe fallback applies meanwhile."""
    routes: dict[str, dict[str, Any]] = {}
    for reason in failures:
        owner, action = next(
            ((o, a) for prefix, o, a in REVIEW_ROUTES if reason.startswith(prefix)),
            ("data_steward", "Review the record schema and resubmit."),
        )
        entry = routes.setdefault(owner, {"owner": owner, "actions": [], "reasons": []})
        entry["reasons"].append(reason)
        if action not in entry["actions"]:
            entry["actions"].append(action)
    return {
        "review_queue": list(routes.values()),
        "fallback": FALLBACK_BY_TRACK.get(
            record.get("track"), "No plan is generated; data steward reviews the record."
        ),
        "plan_generated": False,
    }


def quality_gate(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted, quarantined = [], []
    for record in records:
        failures = validate_record(record)
        if failures:
            quarantined.append({
                "employee_id": record.get("employee_id"),
                "reasons": failures,
                "routing": route_quarantine(record, failures),
                "masked_record": _mask_pii(record),
            })
        else:
            accepted.append(deepcopy(record))
    return accepted, quarantined
