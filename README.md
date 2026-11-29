# L&D Competency Pipeline: Assignment I

This folder holds our working prototype, the synthetic data it runs on, the tests,
the outputs from each pipeline stage and the architecture report (PDF). Every
employee record here is made up. Please don't swap in real HR data.

## Running it

From this folder:

```bash
python3 src/ld_pipeline.py                    # full run with the default release-crunch event
python3 -m unittest discover -s tests -v      # 17 tests
python3 report/build_report.py                # rebuilds the PDF (needs ReportLab)
```

You can also feed in your own schedule change. The run prints the before and after
timeline for each case:

```bash
python3 src/ld_pipeline.py --event-id LIVE-01 --event-type approved_leave \
  --start-date 2026-12-01 --end-date 2026-12-12 --weekly-hours 3
python3 src/ld_pipeline.py --event-file my_event.json
```

An invalid event (for example `--weekly-hours 0`) is rejected and logged. A custom
event overwrites `outputs/`, so run it again with no arguments to get the default
outputs back.

The pipeline only uses the Python standard library. ReportLab is needed only to
rebuild the PDF, which is already included.

## How it is organised

The code and outputs follow the pipeline stages, so you can look at what each stage
received and produced.

| Stage | Code (`src/stages/`) | Output (`outputs/`) |
|---|---|---|
| 1. Ingestion into Bronze, with retry | `stage1_ingestion.py` | `01_ingestion/bronze_records.json`, `bronze_catalogue.json` |
| 2. Quality gate, PII masking, quarantine routing | `stage2_quality_gate.py` | `02_quality_gate/silver_accepted.json`, `quarantine.json` |
| 3. Ad-hoc KT / meeting-note parsing | `stage3_adhoc_documents.py` | `03_adhoc_documents/adhoc_extractions.json` |
| 4. Shared feature transform | `stage4_feature_store.py` | `04_feature_store/feature_store.json` |
| 5. Plans, rubrics, checkpoints | `stage5_plan_generation.py` | `05_plan_generation/baseline_plans.json` |
| 6. Schedule event and recalculation | `stage6_schedule_events.py` | `06_schedule_events/schedule_recalculation.json` |
| 7. Role-based views | `stage7_access_control.py` | `07_access_control/role_views.json` |
| Run log | `src/ld_pipeline.py` (runs the stages, CLI) | `logs/execution_log.jsonl` |

Shared constants, versions and the catalogue loader are in `src/stages/common.py`.

Other files:

- `data/synthetic_cases.json`: three valid journeys (onboarding, promotion, Azure PoC) and one deliberately broken record (SYN-004).
- `data/learning_catalogue.json`: the versioned module and rubric catalogue (CAT-2026.11).
- `tests/test_pipeline.py`: behaviour and safety tests.
- `report/architecture_report.md` and `report/build_report.py`: report source and the script that renders it with the two diagrams.
- `report/architecture_report.pdf`: the report we are submitting.
- `demo/walkthrough.md`: the five-minute demo script.
- `demo/assignment-pipeline-demo.webm`: a short screen recording of a live pipeline run.

## What the prototype doesn't do

The storage layers and enterprise integrations are designed in the report, but here
they are JSON files. We haven't set up an HRMS connection, vector database, OLAP or
OLTP service, or event broker. The rules are transparent recommendations, not an
employment decision model. A person approves every plan. When a PoC deadline can't
be met, the system flags it instead of lowering the pass mark.
