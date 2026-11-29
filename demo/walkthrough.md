# Five-minute demo script

**Before starting:** from `lnd_submission/`, run `python3 src/ld_pipeline.py` and
open the files below in an editor. Everything is synthetic and runs locally. If a
recording is needed, QuickTime screen recording is fine.

| Time | Show | What to say |
|---|---|---|
| 0:00–0:20 | `data/synthetic_cases.json` | We have three journeys: onboarding, promotion and an Azure PoC. SYN-004 is a fourth record we broke on purpose. |
| 0:20–0:55 | `outputs/02_quality_gate/quarantine.json` | SYN-004 is stopped for four reasons: no JD version, an old rubric catalogue (`CAT-2025.04`), an email address in the notes, and conflicting evidence. The email is masked. Each reason goes to the person who can fix it, and the employee gets standard induction in the meantime. It never reaches the feature store. |
| 0:55–1:20 | `outputs/03_adhoc_documents/adhoc_extractions.json` | The KT note and PoC kickoff notes are parsed with a hash and the sentence each skill came from. Power BI and Key Vault weren't in the JD or brief, so they are held for confirmation and sent to L&D. They aren't used in features yet. |
| 1:20–1:45 | `outputs/04_feature_store/feature_store.json` | One shared function computes every feature: skill gaps, the informal handoff gap, promotion gap, stack delta, weekly hours and upcoming busy windows. |
| 1:45–2:40 | `outputs/05_plan_generation/baseline_plans.json` | One plan per journey. Azure comes before CI/CD and Kubernetes. Each module has a practical task, a pass mark and an SME sign-off. SYN-002's checkpoint moves from 17 to 18 Dec to avoid client travel. |
| 2:40–3:45 | Terminal, **live**: `python3 src/ld_pipeline.py --event-id LIVE-01 --event-type approved_leave --start-date 2026-12-01 --end-date 2026-12-12 --weekly-hours 3`, then `python3 src/ld_pipeline.py` | Show the before/after timelines printed for each case. Then run the default release crunch (6 down to 1.5 h/week). The PoC can't finish before its 18 Dec deadline (it now ends 28 Dec), so it is flagged as at risk and the pass mark stays the same. Optionally show `--weekly-hours 0` being rejected. |
| 3:45–4:15 | `outputs/07_access_control/role_views.json` | Compare the views for SYN-002. The manager sees appraisal notes; the employee and L&D partner don't. The SME only sees the evaluation tasks under a pseudonym. Nobody sees the raw 360 notes. |
| 4:15–4:35 | `outputs/logs/execution_log.jsonl` | Every stage logs a run ID, timestamp and status, from ingestion through to access control. |
| 4:35–5:00 | `report/architecture_report.pdf` and the tests | Briefly show the architecture, the privacy controls and the trade-offs table. Run `python3 -m unittest discover -s tests -v`: 17 tests pass. |

**To close:** in production this would use approved enterprise sources and real
storage and event infrastructure. For the demo we use only synthetic records and
local JSON files.
