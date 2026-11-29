"""Runs the synthetic L&D pipeline end to end, one stage at a time.

Stage code lives in src/stages/; each stage writes its outputs to a numbered
folder under outputs/ so the run can be followed stage by stage.
"""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from stages.common import (
    CATALOGUE_VERSION, DATA_DIR, FEATURE_VERSION, MODULES, PIPELINE_VERSION,
    RULE_VERSION, QualityError,
)
from stages.stage1_ingestion import ingest
from stages.stage2_quality_gate import quality_gate, route_quarantine, validate_record
from stages.stage3_adhoc_documents import parse_adhoc_documents
from stages.stage4_feature_store import FEATURE_METADATA, compute_features
from stages.stage5_plan_generation import generate_plan
from stages.stage6_schedule_events import (
    DEFAULT_EVENT, apply_schedule_event, validate_schedule_event,
)
from stages.stage7_access_control import ROLE_POLICIES, build_role_view

__all__ = [
    "CATALOGUE_VERSION", "MODULES", "QualityError", "apply_schedule_event",
    "build_role_view", "compute_features", "generate_plan", "parse_adhoc_documents",
    "quality_gate", "route_quarantine", "run_pipeline", "validate_record",
    "validate_schedule_event",
]

STAGE_DIRS = {
    "ingestion": "01_ingestion",
    "quality_gate": "02_quality_gate",
    "adhoc_documents": "03_adhoc_documents",
    "feature_store": "04_feature_store",
    "plan_generation": "05_plan_generation",
    "schedule_events": "06_schedule_events",
    "access_control": "07_access_control",
}


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def run_pipeline(
    input_path: Path,
    output_dir: Path,
    event: dict[str, Any] | None = None,
    catalogue_path: Path = DATA_DIR / "learning_catalogue.json",
) -> dict[str, Any]:
    """Ingestion -> quality gate -> ad-hoc parsing -> features -> plans -> schedule event -> role views."""
    stage = {name: output_dir / folder for name, folder in STAGE_DIRS.items()}
    log_path = output_dir / "logs" / "execution_log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("", encoding="utf-8")
    run_id = f"run-{datetime.now().strftime('%Y%m%dT%H%M%S')}"

    def log(stage_name: str, status: str, details: dict[str, Any]) -> None:
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(json.dumps({
                "timestamp": datetime.now().astimezone().isoformat(),
                "run_id": run_id,
                "stage": stage_name,
                "status": status,
                "details": details,
            }) + "\n")

    landed = ingest(input_path, catalogue_path, stage["ingestion"], log)
    payload = landed["records"]
    records = payload["records"]
    log("ingestion", "passed", {
        "bronze_records": len(records),
        "dataset_version": payload.get("dataset_version"),
        "catalogue_version": landed["catalogue"].get("catalogue_version"),
    })

    accepted, quarantined = quality_gate(records)
    _write(stage["quality_gate"] / "silver_accepted.json", accepted)
    _write(stage["quality_gate"] / "quarantine.json", quarantined)
    log("quality_gate", "passed", {
        "accepted": len(accepted),
        "quarantined": len(quarantined),
        "routed_to": sorted({q["owner"] for item in quarantined for q in item["routing"]["review_queue"]}),
    })

    adhoc_by_employee = {record["employee_id"]: parse_adhoc_documents(record) for record in accepted}
    adhoc_rows = [doc for docs in adhoc_by_employee.values() for doc in docs]
    _write(stage["adhoc_documents"] / "adhoc_extractions.json", adhoc_rows)
    log("adhoc_parsing", "passed", {
        "documents": len(adhoc_rows),
        "candidates_pending_confirmation": sum(len(doc["extracted"]) for doc in adhoc_rows),
    })

    feature_rows = [compute_features(record) for record in accepted]
    _write(stage["feature_store"] / "feature_store.json", {
        "feature_version": FEATURE_VERSION,
        "materialization": "offline_and_online_share_compute_features",
        "rows": feature_rows,
        "metadata": FEATURE_METADATA,
    })
    log("feature_store", "passed", {"rows": len(feature_rows), "feature_version": FEATURE_VERSION})

    baseline_plans = [
        generate_plan(record, features, version="v1")
        for record, features in zip(accepted, feature_rows)
    ]
    versions = {
        "dataset_version": payload.get("dataset_version", "unversioned"),
        "pipeline_version": PIPELINE_VERSION,
        "feature_version": FEATURE_VERSION,
        "rule_version": RULE_VERSION,
        "rubric_catalogue_version": CATALOGUE_VERSION,
    }
    _write(stage["plan_generation"] / "baseline_plans.json", {**versions, "plans": baseline_plans})
    log("plan_generation", "passed", {"plans": len(baseline_plans), "rule_version": RULE_VERSION})

    event = deepcopy(event or DEFAULT_EVENT)
    try:
        validate_schedule_event(event)
    except QualityError as exc:
        log("schedule_event", "rejected", {"event_id": event.get("event_id"), "reason": str(exc)})
        raise
    updated_plans, diffs = [], []
    for record, plan in zip(accepted, baseline_plans):
        updated, diff = apply_schedule_event(record, plan, event)
        updated_plans.append(updated)
        diffs.append(diff)
    _write(stage["schedule_events"] / "schedule_recalculation.json", {
        **versions,
        "schedule_event": event,
        "timeline_diffs": diffs,
        "updated_plans": updated_plans,
    })
    log("schedule_event", "passed", {"updated": len(updated_plans), "event_id": event["event_id"]})

    role_views = [
        build_role_view(role, record, plan, adhoc_by_employee[record["employee_id"]])
        for record, plan in zip(accepted, updated_plans)
        for role in ROLE_POLICIES
    ]
    _write(stage["access_control"] / "role_views.json", role_views)
    log("access_control", "passed", {"views": len(role_views), "roles": sorted(ROLE_POLICIES)})

    return {
        **versions,
        "baseline_plans": baseline_plans,
        "updated_plans": updated_plans,
        "schedule_event": event,
        "timeline_diffs": diffs,
        "quarantined": quarantined,
    }


def _print_timeline_summary(outputs: dict[str, Any]) -> None:
    event = outputs["schedule_event"]
    print(f"Quality gate: {len(outputs['baseline_plans'])} accepted, "
          f"{len(outputs['quarantined'])} quarantined "
          f"({', '.join(q['employee_id'] for q in outputs['quarantined']) or 'none'})")
    for item in outputs["quarantined"]:
        owners = ", ".join(q["owner"] for q in item["routing"]["review_queue"])
        print(f"  {item['employee_id']} routed to: {owners}")
    print(f"Schedule event {event['event_id']} ({event['event_type']}): "
          f"{event['start_date']} to {event['end_date']} at {event['weekly_hours']} h/week")
    for before, after in zip(outputs["baseline_plans"], outputs["updated_plans"]):
        print(f"\n{before['employee_id']} [{before['track']}] "
              f"{before['plan_version']} -> {after['plan_version']}")
        for old, new in zip(before["modules"], after["modules"]):
            print(f"  {old['title']:<36} due {old['due_date']} -> {new['due_date']}  "
                  f"checkpoint {new['evaluation']['checkpoint_date']}")
        if after["assignment_deadline"]:
            status = "AT RISK" if after["deadline_risk"] else "on track"
            print(f"  Assignment deadline {after['assignment_deadline']}: {status}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the synthetic L&D pipeline.")
    parser.add_argument("--input", type=Path, help="Synthetic dataset JSON")
    parser.add_argument("--output-dir", type=Path, help="Directory for output artifacts")
    parser.add_argument("--event-file", type=Path, help="JSON file containing one schedule event")
    parser.add_argument("--event-id")
    parser.add_argument("--event-type")
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--weekly-hours", type=float)
    return parser.parse_args()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    args = _parse_args()
    event = deepcopy(DEFAULT_EVENT)
    if args.event_file:
        event = json.loads(args.event_file.read_text(encoding="utf-8"))
    overrides = {
        "event_id": args.event_id,
        "event_type": args.event_type,
        "start_date": args.start_date,
        "end_date": args.end_date,
        "weekly_hours": args.weekly_hours,
    }
    event.update({key: value for key, value in overrides.items() if value is not None})
    try:
        result = run_pipeline(
            args.input or root / "data" / "synthetic_cases.json",
            args.output_dir or root / "outputs",
            event,
        )
    except QualityError as exc:
        raise SystemExit(f"Pipeline stopped (fail-closed): {exc}") from None
    _print_timeline_summary(result)
