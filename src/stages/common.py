"""Shared versions, registries, catalogue loading and helpers used by every stage."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

PIPELINE_VERSION = "1.1.0"
FEATURE_VERSION = "features-1.1"
RULE_VERSION = "rules-1.1"
PLAN_VERSION = "plan-1.0"
APPROVED_CATALOGUE_VERSIONS = {"CAT-2026.11"}
HIGH_LOAD_WINDOW_TYPES = {"release", "audit", "travel", "poc_demo", "quarter_end", "shift_duty"}
HIGH_LOAD_HORIZON_DAYS = 28
ADHOC_DOC_TYPES = {"transcript", "kt_document", "meeting_notes", "poc_brief"}
TRACKS = {"onboarding", "promotion", "work_stack_shift"}
APPROVED_VERSIONS = {"JD-PA-3.2", "JD-AS-2.0", "JD-ATL-2.1", "BRIEF-AZPOC-1.0"}


class QualityError(ValueError):
    """Raised when an input does not pass required quality or leakage checks."""


def _walk_values(value: Any):
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key), child
            yield from _walk_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_values(child)


def _parse_window(window: dict[str, Any]) -> tuple[date, date]:
    return date.fromisoformat(window["start_date"]), date.fromisoformat(window["end_date"])


def _norm(skill: str) -> str:
    aliases = {
        "azure cloud": "azure",
        "azure fundamentals": "azure",
        "k8s": "kubernetes",
        "ci/cd": "ci_cd",
        "cicd": "ci_cd",
        "stakeholder handoffs": "stakeholder_handoffs",
        "legacy tools": "legacy_tools",
        "people leadership": "people_leadership",
        "stakeholder management": "stakeholder_management",
    }
    key = skill.strip().lower()
    return aliases.get(key, key.replace(" ", "_"))



def load_catalogue(path: Path = DATA_DIR / "learning_catalogue.json") -> tuple[str, dict[str, dict[str, Any]]]:
    """Load the versioned learning and rubric catalogue; refuse unapproved versions."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    version = payload.get("catalogue_version")
    if version not in APPROVED_CATALOGUE_VERSIONS:
        raise QualityError(f"unapproved_catalogue_version:{version}")
    modules = {
        item["module_id"]: {
            "title": item["title"],
            "skills": set(item["skills"]),
            "hours": item["hours"],
            "prerequisites": item["prerequisites"],
            "task": item["task"],
            "threshold": item["pass_threshold_out_of_5"],
        }
        for item in payload["modules"]
    }
    return version, modules


CATALOGUE_VERSION, MODULES = load_catalogue()
