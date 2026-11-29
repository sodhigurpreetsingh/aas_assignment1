"""Stage 3: parse ad-hoc KT notes, transcripts and meeting notes with provenance."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .common import MODULES, _norm

# Rule-based lexicon for ad-hoc document parsing; production would use governed extraction.
SKILL_LEXICON = {
    "legacy_tools": ("legacy", "reporthub"),
    "stakeholder_handoffs": ("handed off", "handoff", "hand off"),
    "sql": ("sql",),
    "python": ("python",),
    "power_bi": ("power bi",),
    "azure": ("azure",),
    "kubernetes": ("kubernetes", "aks", "k8s"),
    "ci_cd": ("github actions", "ci/cd", "pipeline"),
    "secrets_management": ("key vault", "secrets"),
    "architecture": ("architecture",),
    "people_leadership": ("delegation", "coaching"),
}


def parse_adhoc_documents(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract candidate responsibilities with provenance; nothing is trusted until a human confirms it."""
    required = {_norm(s) for s in record["target_role"]["required_skills"]}
    covered = set().union(*(module["skills"] for module in MODULES.values()))
    parsed = []
    for doc in record.get("adhoc_documents", []):
        sentences = re.split(r"(?<=[.!?])\s+", doc["text"].strip())
        extracted = []
        for skill, keywords in SKILL_LEXICON.items():
            snippet = next(
                (s for s in sentences if any(k in s.lower() for k in keywords)),
                None,
            )
            if snippet is None:
                continue
            extracted.append({
                "skill": skill,
                "evidence_snippet": snippet,
                "reconciliation": (
                    "matches_formal_jd_or_brief" if skill in required
                    else "candidate_unsaid_responsibility"
                ),
                "catalogue_coverage": "covered" if skill in covered else "uncovered_route_to_l_and_d",
                "status": "pending_human_confirmation",
            })
        parsed.append({
            "employee_id": record["employee_id"],
            "doc_id": doc["doc_id"],
            "doc_type": doc["doc_type"],
            "source": doc["source"],
            "version": doc["version"],
            "captured_at": doc["captured_at"],
            "document_sha256": hashlib.sha256(doc["text"].encode("utf-8")).hexdigest(),
            "reconciled_against": record["target_role"]["jd_version"],
            "extracted": extracted,
            "used_in_features": False,
        })
    return parsed
