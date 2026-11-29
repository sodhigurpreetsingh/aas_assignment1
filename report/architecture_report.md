# End-to-End Data & Feature Pipeline for an AI-Enabled L&D System

**Architecting AI Systems: Assignment I**

**Group members:** [Name (Student ID)], [Name (Student ID)], [Name (Student ID)]

**Course / section:** [Course code and section]

**Prototype:** Python 3, rule-based engine, synthetic records only (no real employee data)

**Versions used in this report:** Pipeline 1.1.0, features 1.1, rules 1.1, rubric catalogue CAT-2026.11

## Executive summary

We were asked to design a system that builds personalised learning plans for three
kinds of employee transition: a new hire settling in, an employee working towards a
promotion, and an employee moved onto a short project or PoC with an unfamiliar
tech stack. Each plan needs objective completion criteria. It also has to adjust
itself when the employee's working week changes.

Our design takes evidence about the employee and the target role, checks it, turns
it into a small set of well-defined features, and uses transparent rules to pick
and order training modules from a versioned catalogue. Every module comes with a
practical task, a pass mark and a named human reviewer. When a schedule event
arrives (a release crunch, approved leave, client travel), the plan is recalculated
and saved as a new version next to the old one.

We kept the "AI" deliberately modest. The system recommends and drafts; people
decide. It never approves a promotion, rejects a candidate or fails anyone's
probation. When a schedule change makes a PoC deadline unrealistic, it raises a
flag for the manager instead of quietly lowering the pass mark.

The prototype runs locally on synthetic data. Each pipeline stage is a separate
Python module and writes its output to its own numbered folder, so the whole run can
be followed step by step. The production storage layers (warehouse, vector store,
operational database) are designed in this report but simulated with JSON files.

## 1. CONOPS and problem framing

### The three journeys

| Journey | What the system looks at | What it produces | Who reviews |
|---|---|---|---|
| New-hire onboarding | Resume skills, interview strengths and gaps, versioned JD, confirmed Week-1 "unsaid" expectations | An ordered onboarding plan with practical checks | Hiring manager and employee confirm the informal expectations; L&D checks the plan; an SME assesses each task |
| Promotion / role growth | Current and target JD, competency matrix, appraisals, project history, 360 / mentor feedback | The competency gaps for the target role and a plan to close them | Employee and manager review the evidence; L&D checks relevance; only the promotion committee decides on promotion |
| Temporary assignment / PoC | Current stack, versioned PoC brief, target platform, delivery deadline, schedule | A short ramp-up plan in prerequisite order, plus a deadline-risk flag | PoC manager confirms scope and capacity; an SME reviews the demo; the employee confirms the schedule |

### Personas and what they can and cannot do

| Persona | Responsibilities | Not allowed to |
|---|---|---|
| Employee | See their own plan, correct wrong information, request schedule changes, see their rubrics | See other people's records or private reviewer notes |
| Hiring / reporting / PoC manager | Confirm role or assignment context and capacity, approve schedule changes, nominate reviewers | Override restricted HR evidence or turn a recommendation into an employment decision |
| L&D partner | Maintain the catalogue and rubrics, check plans are relevant and the workload is realistic | Read interview or committee notes without a specific reason |
| SME assessor | Score assigned practical tasks against the rubric and sign off | See unrelated HR material or decide on promotion or probation |
| HR data steward / privacy role | Own source quality, access, retention, correction and audit | Use the records for anything other than L&D |

### Run modes

- **Batch:** prepare pre-joining plans and refresh development plans for each promotion cycle.
- **On demand:** create or revise a plan after a Week-1 check-in, a promotion nomination or a PoC assignment.
- **Event driven:** react to approved leave, shift changes, releases, travel, sprints or PoC milestones and save a new timeline version.

Operating constraints we designed around: role and JD versions must be current;
HR data is shared on a least-privilege basis; employees can see and correct what is
held about them; workload has to be realistic; every recommendation must be
explainable; and nothing that happened after the decision date may be used to make
the decision.

### Things the system must never do

1. Select, reject or promote anyone, or fail a probation.
2. Use leave, shift pattern, protected characteristics or proxies for them to lower a
   competency score or restrict access to learning.
3. Show interview, committee, calendar or 360 notes to someone without a need to see them.
4. Use future outcomes (promotion results, PoC results, post-training scores) as
   inputs to a recommendation.
5. Quietly accept an unversioned JD, an unresolved contradiction, a missing schedule
   feed or a record containing personal contact data.
6. Shorten an assessment or lower its pass mark to fit a deadline.

### How we would measure success

These are proposed targets, not measured results. The prototype shows how each one
would be measured.

| Metric | Proposed target | How it is measured, and by whom |
|---|---|---|
| Plan relevance | At least 85% of recommended modules rated relevant by the employee and manager / SME | Monthly sample review by L&D |
| Rubric clarity | At least 90% of assessors say the task, evidence and pass mark are clear | After each assessment, L&D |
| Schedule-update latency | 95% of accepted schedule events produce a new plan version within 60 seconds | Event timestamps, platform team |
| Skill lift | Median gain of one rubric level, or 20%, on an equivalent before/after task | Matched evidence, L&D and SMEs, reported in aggregate |
| Shift / leave fairness | Same skill evidence gives the same skill-gap features regardless of shift or leave; completion-rate gap of 10 points or less between capacity groups | Monthly fairness check on privacy-safe aggregates |
| Auditability | Every plan links back to its input snapshot, source versions, feature and rule versions, reviewer and schedule diffs | Completeness query per run, data steward |
| Quality gate | Every record with a missing version, personal data or a declared conflict is stopped before features are built | Automated negative tests on every release |
| Availability (production) | 99.5% per month for the plan and event APIs | Service dashboard, operations |

## 2. Ingestion and multi-layer storage

### Data sources

| Category | Examples | How it arrives |
|---|---|---|
| Employee and role profile | Resume, JD, interview feedback, appraisal, project history, 360 / mentor feedback, Week-1 notes, PoC brief | Batch and on demand. Each item carries source, purpose, author role, timestamp, consent context and version |
| Learning and rubric catalogue | Modules, prerequisites, practical tasks, rubric and pass mark, reviewer role | Published by L&D as a versioned file. The prototype ingests `data/learning_catalogue.json` (CAT-2026.11) and refuses any unapproved version |
| Schedule and workload | HRMS leave and shifts, calendar availability, sprint, release and PoC milestones, travel | Event feed plus a periodic check. A late or missing feed is reported, never treated as free time |
| Ad-hoc documents | Transcripts, KT documents, meeting notes | Restricted landing area: file checks, text extraction, PII scan, source and date recorded, human confirmation before use. The prototype parses a KT note (SYN-001) and PoC kickoff notes (SYN-003) |

### Storage layers

[DIAGRAM: architecture]

| Layer | What it holds and how it is protected | In the prototype |
|---|---|---|
| Bronze (raw) | Source files exactly as received, with source ID, arrival time, version and checksum. Encrypted, with access limited to ingestion and data stewards | `outputs/01_ingestion/` |
| Silver (cleansed) | Records that passed validation, in one schema, with normalised skill names, approved versions and provenance. Rejected records are kept separately and masked | `outputs/02_quality_gate/` |
| OLAP warehouse | Point-in-time feature snapshots, plan relevance, rubric results, fairness and drift measures, keyed by pseudonymous ID | `outputs/04_feature_store/` |
| Vector / document store | Chunks and embeddings of current JDs, rubrics, PoC guides and KT documents. Every result returns its source, version and access label | Designed only. The prototype uses keyword rules instead |
| OLTP operational store | The active plan, module status, schedule, approvals and event offsets, for fast employee and manager views | `outputs/05_plan_generation/` and `outputs/06_schedule_events/` |

Schedule changes travel on an event bus to a recalculation worker. The worker saves a
new plan version and a before/after diff in the operational store and sends a
notification. Analytics reads minimised copies later. It never queries raw HR notes.

### Handling Week-1 notes, PoC briefs and other informal documents

Informal documents are useful, but they are also where mistakes and over-sharing
happen, so we treat anything extracted from them as a suggestion, not a fact. In
production the intake would check who sent the document and whether they are allowed
to, store a hash and an access label, extract the text (OCR only if needed), scan for
personal data and split it into chunks that remember where they came from.

The prototype shows the same idea with a simple keyword list instead of OCR or
embeddings. Each document must carry an ID, type, source, version and capture date,
and anything dated after the snapshot is rejected. For every skill it finds, the parser
keeps the sentence it came from and compares it with the versioned JD or brief. The
skill is labelled either `matches_formal_jd_or_brief` or
`candidate_unsaid_responsibility`. Skills that no catalogue module covers are marked
`uncovered_route_to_l_and_d`. Nothing extracted is used in features until the
manager and employee confirm it.

The sample data shows why this matters. SYN-001's KT note reveals that the team
expects a Power BI summary in the Monday stand-up, which the JD never mentions.
SYN-003's kickoff notes add an Azure Key Vault requirement that is missing from the
PoC brief. Both are held for confirmation and passed to L&D, because the catalogue
has no module for either yet.

### Reliability and provenance

The ingestion stage lands both the employee dataset and the catalogue in Bronze
before anything else touches them. Transient read errors are retried up to three
times, and each retry and any final failure is written to the log. Validation
failures carry a reason code. In production we would add idempotency keys, a
dead-letter queue, checksums, source offsets and exponential backoff, and only allow
replay with the original idempotency key.

## 3. Data quality gates and privacy

### What the quality gate checks

| Check | Rule | Evidence in the prototype |
|---|---|---|
| Schema and types | Employee ID, a known track, as-of date, skills, target role and numeric capacity are required | Every record is checked before features are built |
| JD / brief version | Must be present and in the approved register | SYN-004 has no version and is quarantined |
| Rubric catalogue version | Must reference the approved catalogue CAT-2026.11 | SYN-004 points to the outdated CAT-2025.04 and is quarantined |
| Required competencies | The target role must list its skills | A missing list cannot produce a plan |
| Schedule capacity | Weekly learning hours must be between 0 and 40 | Missing or out-of-range capacity blocks the plan |
| High-load windows | Known type (release, audit, travel, PoC demo, quarter end, shift duty) and valid dates | A broken calendar signal is quarantined, not treated as free time |
| Ad-hoc documents | ID, type, source, version and capture date required; nothing dated after the snapshot | A test rejects a KT note dated after the as-of date |
| Personal data | Free text is scanned for email addresses and phone numbers | SYN-004's email appears only as `[REDACTED_EMAIL]` in quarantine |
| Conflicting evidence | Declared contradictions are held for a person to resolve | SYN-004 says SQL is both a strength and absent, so it is quarantined |
| Leakage | Future outcome fields such as `post_training_score` are refused | A test confirms the feature step rejects them |
| Prerequisites | Catalogue cycles are refused, and a prerequisite must finish before the module that needs it starts | A test checks Azure comes before Kubernetes and CI/CD |

### Quarantine and fallback routing

The gate fails closed: a rejected record never reaches the feature store. Simply
parking it is not enough, though. Someone has to fix it, and the employee still
needs something in the meantime. Each reason code is therefore sent to the person
who can actually fix it, and every track has a safe fallback that does not depend on
the bad record.

| Reason | Routed to | Action |
|---|---|---|
| Personal data found | Privacy steward | Remove the contact details and resubmit |
| Conflicting evidence | Hiring or reporting manager | Reconcile the evidence with the assessor |
| Missing or outdated JD / brief | Role owner / HRBP | Link to an approved, versioned JD or brief |
| Outdated rubric catalogue | L&D partner | Re-link to the current catalogue |
| Schedule or calendar problems | Workforce management | Restore or correct the HRMS feed |
| Ad-hoc document problems, anything else | Data steward | Fix provenance or schema and re-ingest |

The fallbacks are: standard company induction only for a new hire; no change to the
existing plan (and nothing sent to the committee) for a promotion candidate; and a
notification to the PoC manager for an assignment. For SYN-004 the run sends four
reasons to four different owners and applies the onboarding fallback
(`outputs/02_quality_gate/quarantine.json`).

### Privacy, access control and the DPDP Act

This section describes how the design lines up with good practice. It is not legal
advice or a compliance certificate. Before going live, the organisation would need
its privacy and legal teams to confirm its obligations as a Data Fiduciary. The
controls we would expect are: a clear purpose and notice, collecting only what is
needed, letting people correct their data, using it only for L&D, set retention and
deletion periods, proper security, contracts with processors, breach escalation, and
a grievance contact, in line with India's Digital Personal Data Protection Act and
its rules.

Access control has to be enforced in the API and storage layers, not just hidden in
the user interface. Interview notes, committee inputs and 360 notes are more
sensitive than the learning gaps derived from them, and are labelled accordingly.
Calendar data is reduced to capacity and window dates only; private meeting titles
never reach the plan.

The prototype shows this with role-based views (`outputs/07_access_control/role_views.json`).
For each plan, `build_role_view` returns only what that role may see, lists what was
withheld so it can be audited, and refuses unknown roles.

| Role | Can see | Cannot see |
|---|---|---|
| Employee | Own plan, rubrics, checkpoints, gap skills, learning capacity, ad-hoc items to confirm | Interview, appraisal and 360 notes, evidence-based scores, shift and calendar windows |
| Manager | Plan, all features, capacity, high-load windows, shift pattern, interview and appraisal notes, ad-hoc items | Raw 360 notes (only their effect on the features) |
| L&D partner | Plan, learning features without the evidence-based scores, capacity | All HR notes, shift and calendar windows, ad-hoc text |
| SME assessor | Evaluation tasks, rubric, pass mark and checkpoint date, under a pseudonymous ID | Everything else, including the employee's ID |

## 4. Feature engineering and the feature store

All features come from one function, `compute_features`, in
`src/stages/stage4_feature_store.py`. It is deterministic and versioned, and the same
code is used for batch snapshots and for on-demand plans, so there is no second code
path that could drift (this is how we avoid training-serving skew). In the prototype
the feature store is a JSON file with metadata. In production we would serve a
point-in-time offline store and a low-latency online store from the same
transformation release.

| Feature | Source and formula | Safeguard |
|---|---|---|
| `skill_gap_count` | Target skills not yet observed; for promotion, also competencies below the target level | Only evidence available at the snapshot date; normalised skill names |
| `skill_gap_ratio` | Gap count / number of required skills | Same code offline and online |
| `profile_role_match_ratio` | Share of target skills found in resume, current skills or project history | Snapshot-bound evidence with provenance |
| `feedback_strength_count` | Number of distinct strengths in interview, appraisal and 360 feedback | A count only, not a personality or performance score |
| `improvement_severity` | Highest severity a human recorded (1 to 3), 0 if none | No sentiment model; scale is validated |
| `unsaid_responsibility_delta` | Week-1 responsibilities the employee does not yet have | Must be confirmed by employee and manager |
| `promotion_readiness_gap` | Share of target competencies below the required level (promotion only) | A development signal, never a promotion verdict |
| `stack_delta_count` | Target stack skills the employee lacks (PoC / assignment only) | Kept separate from permanent role assessment |
| `ramp_up_urgency_days` | Days from the snapshot to the assignment deadline | Affects scheduling only; never relaxes a rubric |
| `weekly_available_hours` | Approved weekly learning capacity | Changes dates only, never scores or pass marks |
| `upcoming_high_load_windows` | Release, audit, travel or PoC-demo windows in the next 28 days | Only window type and dates are stored |
| `upcoming_high_load_days` | Weekdays inside those windows in the next 28 days | Moves checkpoints only |

**Leakage.** The feature step refuses records containing future outcome fields
(promotion result, PoC outcome, post-training score). For training or backtesting,
joins must be point-in-time: only evidence created on or before the cutoff can
contribute, and outcomes are only joined after the prediction window. Every feature
row carries its schema, source timestamps, transform version and catalogue version.
We do not train a predictive model on the synthetic data.

**Fairness.** We handle the shift and leave problem structurally: shift pattern and
approved leave are never skill features. Our tests change an employee's learning
hours and check that their skill-gap and promotion-gap features stay exactly the same.
In production, fairness monitoring would compare groups only above a minimum size and
after normalising for the learning time people actually had.

## 5. Plans, evaluation criteria and the schedule engine

### Building the plan

The rules map each skill gap to catalogue modules and pull in their prerequisites
recursively. A topological sort then puts prerequisites first. Every module has an
hour estimate, a practical task, three rubric dimensions (technical correctness,
practical execution, reasoning and documentation), a pass mark out of 5 and a
designated SME with manager sign-off. Pass marks belong to the catalogue and do not
change with track, shift, leave or urgency. If no approved module covers a gap, the
gap is surfaced to L&D instead of being made up.

The sample catalogue includes Team Handoffs and Legacy Tools, Architecture and
Trade-off Design, People Leadership and Delegation, Azure Cloud Fundamentals,
Kubernetes Foundations and CI/CD Delivery Basics.

Each evaluation also gets a checkpoint date: the first weekday on or after the due
date that falls outside every known high-load window. For example, SYN-002's
Stakeholder Influence module is due on 17 December, in the middle of client travel,
so its SME checkpoint moves to 18 December. The learning dates and the pass mark stay
the same.

### Recalculating the schedule

The schedule worker takes an event with an ID, type, start and end dates and the
approved weekly capacity. It rebuilds module dates from the same versioned inputs,
working on weekdays only. It keeps prerequisites in order and re-checks checkpoints
against high-load windows. The result is saved as v2, with a diff listing every due
date and checkpoint that moved. Our demonstration event is a two-week release crunch
from 30 November to 13 December 2026 that cuts learning time from 6 to 1.5 hours a
week.

| Case | Before (checkpoint) | After the event (checkpoint) | What it means |
|---|---|---|---|
| SYN-001 Onboarding | Handoffs / Legacy Tools: 2 Dec | 11 Dec, inside the 10–11 Dec release window (checkpoint 14 Dec) | Takes longer; checkpoint avoids the release; same pass mark |
| SYN-002 Promotion | Architecture: 4 Dec; Leadership: 11 Dec; Stakeholder Influence: 17 Dec (18 Dec) | Architecture: 16 Dec (18 Dec); Leadership: 23 Dec; Stakeholder Influence: 29 Dec | Order and human review kept; travel window respected |
| SYN-003 Azure PoC | Azure: 4 Dec; CI/CD: 10 Dec; Kubernetes: 17 Dec | Azure: 15 Dec; CI/CD: 21 Dec; Kubernetes: 28 Dec | Order kept; flagged as at risk because the brief deadline is 18 Dec |

For the PoC case, the system does not pretend the deadline can still be met, and it
does not lower the bar. The manager and employee have to choose: add learning time,
cut scope, re-sequence where prerequisites allow, or move the milestone. In
production the handler would also reject stale versions, ignore duplicate event IDs,
keep leave details private and ask a person to confirm large changes.

Events can be fed in live from the command line, for example
`python3 src/ld_pipeline.py --event-type approved_leave --start-date 2026-12-01
--end-date 2026-12-12 --weekly-hours 3`, or from a JSON file with `--event-file`.
The run prints the before/after timeline for all three cases. An invalid event, such
as zero hours a week, stops the run and is logged as `rejected`.

## 6. Versioning, orchestration, monitoring and drift

Every output records the dataset version, pipeline version, feature version, rule
version, rubric catalogue version, JD or brief version, plan version and event ID.
Running the same data through the same code and rules gives the same features and
schedule. Only timestamps and run IDs differ. Both v1 and the recalculated v2 are
kept, so we can audit a change or roll it back.

[DIAGRAM: pipeline]

`src/ld_pipeline.py` runs the stages in order: ingestion, quality gate, ad-hoc
document parsing, feature store, plan generation, schedule event and access control.
Each stage has its own module in `src/stages/` and its own numbered output folder.
Each stage also writes a structured log entry with run ID, timestamp and status to
`outputs/logs/execution_log.jsonl`. Retries, rejected events and data failures are
logged separately from infrastructure errors. A production orchestrator would add
durable queues, idempotent workers, bounded retries with a dead-letter queue,
alerting and controlled replay.

| What drifts | Trigger | Response |
|---|---|---|
| JDs and competencies | A new JD or competency-matrix version, or a significant skill change | Rebuild affected plans from the approved version; keep the old snapshot for comparison |
| Rubrics and promotion bar | An approved rubric or role-matrix update | New catalogue version; SME review and tests on affected plans |
| New stacks and PoCs | A target skill with no module, or the same gap appearing repeatedly | Send to L&D / SMEs to write content; do not invent training |
| Schedule slippage | Repeated missed checkpoints or frequent rescheduling | Revisit workload assumptions, module hour estimates and manager processes |
| Data quality | Rising rate of missing versions, conflicts, late feeds or personal data | Alert the source owner; quarantine and pause plan creation if needed |
| Fairness | A group gap beyond the agreed tolerance after normalising for opportunity | Pause the affected automation; investigate with HR and privacy |
| Serving skew | Offline and online features no longer match in tests | Block the release; fix the transform and backfill under a new feature version |

Any change to rules or models needs owner approval, test evidence, a versioned
rollout and a rollback path. Because this is a rule-based baseline, "continual
learning" here means governed updates to the catalogue and rules, not the system
quietly adapting itself from employee outcomes.

## 7. Design trade-offs

We made the following choices consciously. Most of them trade some sophistication
for being easier to explain, test and govern, which we think is the right call for
HR data.

| Decision | What we chose | Alternative | Why |
|---|---|---|---|
| Recommendation engine | Transparent rules over a versioned catalogue | ML ranking or an LLM generating plans | With no outcome data, a model would have nothing honest to learn from. Rules are explainable to employees and auditors and cannot make up modules. An LLM could later draft task wording for SMEs to review |
| Bad records | Fail closed, plus routing and a safe fallback | Best-effort plan from partial data | A wrong plan built on a stale JD or leaked personal data costs more than a short delay; the fallback means nobody is left with nothing |
| Ad-hoc documents | Keyword extraction, held for human confirmation | Embeddings or an LLM extractor trusted directly | Simple and auditable for a prototype. Better extraction can be swapped in later because a person still confirms the result |
| Feature computation | One shared function for batch and online | Separate SQL for batch and service code for online | Removes the most common cause of training-serving skew, at the cost of some batch performance |
| Schedule handling | Capacity changes dates only, never scores | Weighting readiness by availability | Keeps leave and shift work from becoming a hidden penalty, which is a fairness requirement |
| Deadline conflicts | Flag the risk to people | Shorten modules or lower the pass mark automatically | Protects what a pass actually means; the trade-off decision belongs to the manager |
| Storage | JSON snapshots per stage locally; separate Bronze, Silver, OLAP, vector and OLTP in production | One database for everything | Separate layers let us apply different access, retention and performance rules; the local version stays small and runs offline |
| Tooling | Python standard library, `unittest`, ReportLab | Spark, Airflow, a feature-store product, cloud services | Keeps the bundle under 8 MB, reproducible on any laptop and free of external data sharing. The stage boundaries map directly onto an orchestrator later |

## 8. Tools, what we built and its limits

**Tools.** We used the Python 3 standard library for ingestion, validation, features,
planning and scheduling; `unittest` for the test suite; and ReportLab to produce this
PDF. This keeps the submission small, lets it run offline, avoids sending any data
to hosted AI services, and keeps every decision inspectable. No enterprise platform
or external model is needed to reproduce our results.

**What the prototype does.** It ingests four synthetic records and a versioned
learning catalogue into Bronze. It quarantines invalid records with reason codes,
owner routing and a safe fallback, and checks JD, brief and catalogue versions. It
masks personal data in quarantine copies. It parses ad-hoc KT and meeting notes with
provenance and compares them with the JD. It computes twelve features with one
shared function and refuses leaked outcomes. It builds three prerequisite-ordered
plans with rubrics and checkpoints that avoid high-load windows. It applies live
schedule events with versioned diffs and a deadline-risk flag. It produces role-based
views for four roles, logs every stage, and is covered by 17 unit tests.

**What is designed but not built.** Real HRMS and calendar connectors; enterprise
identity and storage-level access control; actual warehouse, vector and operational
databases; OCR and embeddings; an event broker; encryption and key management;
retention and deletion workflows; and dashboards. We treat these as deployment work,
not as things the prototype claims to do.

**What we would do next.** Run a small pilot with L&D to check whether the
recommended modules feel relevant in practice. Let SMEs draft tasks with LLM help
under review. Measure how far our module hour estimates are from reality, since the
schedule engine is only as good as those estimates.

## Appendix A: How to reproduce

From the `lnd_submission` folder:

```bash
python3 src/ld_pipeline.py
python3 src/ld_pipeline.py --event-type approved_leave --start-date 2026-12-01 --end-date 2026-12-12 --weekly-hours 3
python3 -m unittest discover -s tests -v
python3 report/build_report.py
```

| Stage | Code | Output folder |
|---|---|---|
| 1. Ingestion | `src/stages/stage1_ingestion.py` | `outputs/01_ingestion/` |
| 2. Quality gate and routing | `src/stages/stage2_quality_gate.py` | `outputs/02_quality_gate/` |
| 3. Ad-hoc documents | `src/stages/stage3_adhoc_documents.py` | `outputs/03_adhoc_documents/` |
| 4. Feature store | `src/stages/stage4_feature_store.py` | `outputs/04_feature_store/` |
| 5. Plan generation | `src/stages/stage5_plan_generation.py` | `outputs/05_plan_generation/` |
| 6. Schedule events | `src/stages/stage6_schedule_events.py` | `outputs/06_schedule_events/` |
| 7. Access control | `src/stages/stage7_access_control.py` | `outputs/07_access_control/` |
| Run log | `src/ld_pipeline.py` (orchestrator) | `outputs/logs/` |

The timed demo script is in `demo/walkthrough.md`. All data is synthetic and should
stay that way.
