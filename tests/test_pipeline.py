import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ld_pipeline import (  # noqa: E402
    QualityError,
    apply_schedule_event,
    build_role_view,
    compute_features,
    generate_plan,
    parse_adhoc_documents,
    quality_gate,
    route_quarantine,
    run_pipeline,
    validate_record,
    validate_schedule_event,
)

ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = json.loads((ROOT / "data" / "synthetic_cases.json").read_text())["records"]

    def test_quality_gate_accepts_three_cases_and_quarantines_malformed_case(self):
        accepted, quarantined = quality_gate(self.records)
        self.assertEqual(len(accepted), 3)
        self.assertEqual(quarantined[0]["employee_id"], "SYN-004")
        self.assertIn("missing_jd_or_brief_version", quarantined[0]["reasons"])
        self.assertIn("pii_detected_quarantine", quarantined[0]["reasons"])
        self.assertIn("conflicting_evidence_quarantine", quarantined[0]["reasons"])
        self.assertIn("[REDACTED_EMAIL]", quarantined[0]["masked_record"]["notes"])
        self.assertNotIn("candidate@example.invalid", json.dumps(quarantined[0]))

    def test_all_three_tracks_get_plans_and_rubrics(self):
        accepted, _ = quality_gate(self.records)
        self.assertEqual({r["track"] for r in accepted}, {"onboarding", "promotion", "work_stack_shift"})
        for record in accepted:
            plan = generate_plan(record)
            self.assertTrue(plan["human_approval_required"])
            self.assertGreater(len(plan["modules"]), 0)
            self.assertTrue(all(m["evaluation"]["human_signoff_required"] for m in plan["modules"]))

    def test_prerequisite_order_is_preserved_in_schedule(self):
        accepted, _ = quality_gate(self.records)
        record = next(r for r in accepted if r["track"] == "work_stack_shift")
        plan = generate_plan(record)
        positions = {m["module_id"]: i for i, m in enumerate(plan["modules"])}
        self.assertLess(positions["cloud_fundamentals"], positions["kubernetes_foundations"])
        self.assertLess(positions["cloud_fundamentals"], positions["delivery_pipeline"])

    def test_schedule_disruption_flags_assignment_deadline_risk(self):
        accepted, _ = quality_gate(self.records)
        record = next(r for r in accepted if r["track"] == "work_stack_shift")
        baseline = generate_plan(record)
        event = {
            "event_id": "TEST-CRUNCH",
            "event_type": "release_crunch",
            "start_date": "2026-11-30",
            "end_date": "2026-12-13",
            "weekly_hours": 1.5,
        }
        updated, _ = apply_schedule_event(record, baseline, event)
        self.assertFalse(baseline["deadline_risk"])
        self.assertTrue(updated["deadline_risk"])

    def test_schedule_event_changes_dates_but_not_skill_features(self):
        accepted, _ = quality_gate(self.records)
        record = accepted[0]
        baseline = generate_plan(record)
        event = {
            "event_id": "TEST-1",
            "event_type": "release_crunch",
            "start_date": "2026-11-30",
            "end_date": "2026-12-13",
            "weekly_hours": 1.5,
        }
        updated, diff = apply_schedule_event(record, baseline, event)
        self.assertEqual(baseline["features"], updated["features"])
        self.assertTrue(diff["prerequisites_preserved"])
        self.assertTrue(diff["changed_due_dates"])

    def test_leakage_fields_are_rejected(self):
        record = deepcopy(self.records[0])
        record["post_training_score"] = 5
        with self.assertRaisesRegex(QualityError, "outcome_leakage_rejected"):
            compute_features(record)

    def test_leave_or_shift_capacity_does_not_change_skill_fitment(self):
        record = deepcopy(self.records[1])
        before = compute_features(record)
        record["schedule"]["weekly_hours"] = 1.5
        after = compute_features(record)
        self.assertEqual(before["skill_gap_ratio"], after["skill_gap_ratio"])
        self.assertEqual(before["promotion_readiness_gap"], after["promotion_readiness_gap"])

    def test_features_use_profile_match_and_human_rated_improvement_severity(self):
        accepted, _ = quality_gate(self.records)
        onboarding = compute_features(accepted[0])
        promotion = compute_features(accepted[1])
        self.assertEqual(onboarding["profile_role_match_ratio"], 0.5)
        self.assertEqual(promotion["improvement_severity"], 3)
        self.assertIn("stakeholder_management", promotion["gap_skills"])
        self.assertEqual(promotion["promotion_readiness_gap"], 0.75)

    def test_invalid_schedule_event_is_rejected(self):
        with self.assertRaisesRegex(QualityError, "schedule_event_capacity_out_of_range"):
            validate_schedule_event({
                "event_id": "BAD", "event_type": "leave",
                "start_date": "2026-11-30", "end_date": "2026-12-01",
                "weekly_hours": 0,
            })

    def test_outdated_rubric_catalogue_version_is_quarantined(self):
        _, quarantined = quality_gate(self.records)
        self.assertIn("outdated_rubric_catalogue_version", quarantined[0]["reasons"])
        record = deepcopy(self.records[0])
        del record["rubric_catalogue_version"]
        self.assertIn("missing_rubric_catalogue_version", validate_record(record))

    def test_high_load_window_moves_checkpoint_but_not_skill_features(self):
        record = deepcopy(self.records[1])
        features = compute_features(record)
        self.assertEqual(features["upcoming_high_load_windows"], 1)
        self.assertEqual(features["upcoming_high_load_days"], 3)
        plan = generate_plan(record)
        stakeholder = next(m for m in plan["modules"] if m["module_id"] == "stakeholder_influence")
        self.assertEqual(stakeholder["due_date"], "2026-12-17")
        self.assertEqual(stakeholder["evaluation"]["checkpoint_date"], "2026-12-18")
        self.assertTrue(stakeholder["evaluation"]["checkpoint_moved_for_high_load"])
        record["schedule"]["high_load_windows"] = []
        without = compute_features(record)
        self.assertEqual(features["gap_skills"], without["gap_skills"])
        self.assertEqual(features["promotion_readiness_gap"], without["promotion_readiness_gap"])

    def test_adhoc_document_parsing_keeps_provenance_and_requires_confirmation(self):
        docs = parse_adhoc_documents(self.records[0])
        self.assertEqual(docs[0]["doc_id"], "KT-PA-001")
        self.assertEqual(len(docs[0]["document_sha256"]), 64)
        self.assertFalse(docs[0]["used_in_features"])
        by_skill = {item["skill"]: item for item in docs[0]["extracted"]}
        self.assertEqual(by_skill["legacy_tools"]["reconciliation"], "matches_formal_jd_or_brief")
        self.assertEqual(by_skill["power_bi"]["reconciliation"], "candidate_unsaid_responsibility")
        self.assertEqual(by_skill["power_bi"]["catalogue_coverage"], "uncovered_route_to_l_and_d")
        self.assertTrue(all(i["status"] == "pending_human_confirmation" for i in by_skill.values()))

    def test_adhoc_document_after_snapshot_is_rejected(self):
        record = deepcopy(self.records[0])
        record["adhoc_documents"][0]["captured_at"] = "2026-12-05"
        self.assertIn("adhoc_document_after_snapshot_cutoff", validate_record(record))

    def test_role_views_restrict_sensitive_evidence(self):
        record = self.records[1]
        plan = generate_plan(record)
        employee = build_role_view("employee", record, plan, [])
        manager = build_role_view("manager", record, plan, [])
        l_and_d = build_role_view("l_and_d_partner", record, plan, [])
        sme = build_role_view("sme_assessor", record, plan, [])
        for view in (employee, manager, l_and_d, sme):
            self.assertNotIn("feedback_360_notes", view["visible"])
        self.assertIn("appraisal_notes", manager["visible"])
        self.assertNotIn("appraisal_notes", employee["visible"])
        self.assertNotIn("improvement_severity", l_and_d["visible"]["learning_features"])
        self.assertEqual(list(sme["visible"]), ["evaluation_tasks"])
        self.assertNotEqual(sme["subject"], record["employee_id"])
        with self.assertRaises(PermissionError):
            build_role_view("vendor", record, plan, [])

    def test_custom_live_event_recalculates_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            outputs = run_pipeline(ROOT / "data" / "synthetic_cases.json", Path(tmp), {
                "event_id": "LIVE-LEAVE", "event_type": "approved_leave",
                "start_date": "2026-12-01", "end_date": "2026-12-05", "weekly_hours": 0.5,
            })
            self.assertEqual(outputs["schedule_event"]["event_id"], "LIVE-LEAVE")
            self.assertTrue(all(d["prerequisites_preserved"] for d in outputs["timeline_diffs"]))
            stages = [json.loads(line)["stage"] for line in (Path(tmp) / "logs" / "execution_log.jsonl").read_text().splitlines()]
            self.assertEqual(stages, [
                "ingestion", "quality_gate", "adhoc_parsing", "feature_store",
                "plan_generation", "schedule_event", "access_control",
            ])


    def test_quarantine_routes_each_reason_to_an_owner_with_safe_fallback(self):
        _, quarantined = quality_gate(self.records)
        routing = quarantined[0]["routing"]
        owners = {q["owner"]: q["reasons"] for q in routing["review_queue"]}
        self.assertIn("pii_detected_quarantine", owners["privacy_steward"])
        self.assertIn("outdated_rubric_catalogue_version", owners["l_and_d_partner"])
        self.assertIn("missing_jd_or_brief_version", owners["role_owner_hrbp"])
        self.assertFalse(routing["plan_generated"])
        self.assertIn("Standard company induction", routing["fallback"])
        unknown = route_quarantine({"track": "promotion"}, ["some_new_reason"])
        self.assertEqual(unknown["review_queue"][0]["owner"], "data_steward")

    def test_ingestion_retries_transient_read_errors(self):
        from stages.stage1_ingestion import read_with_retry
        calls, events = [], []

        class FlakyPath:
            name = "flaky.json"

            def read_text(self, encoding):
                calls.append(1)
                if len(calls) < 3:
                    raise OSError("temporarily unavailable")
                return "{}"

        text = read_with_retry(FlakyPath(), lambda *a: events.append(a))
        self.assertEqual(text, "{}")
        self.assertEqual([e[1] for e in events], ["retry", "retry"])


if __name__ == "__main__":
    unittest.main()
