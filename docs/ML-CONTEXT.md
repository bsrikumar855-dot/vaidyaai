# VaidyaAI: full project context, including the ML workstream (paste into any new session)

Date: 2026-12-18. Team: Suchit Sachin Chopade (AIDS-D, 714025243218), owner of the ML workstream; Shreekumar B (AIDS-D, 714025243206), owner of everything else. Sri Shakthi Institute of Engineering and Technology, Coimbatore.
Companion to Shreekumar's VaidyaAI-CONTEXT.md. This file adds what that one could not see: the ML plan, the docintel contract, the split, the handoffs and the conflicts to settle.
Full ML build plan with task prompts: https://claude.ai/artifact/JZjQXmMMcTugUpTU27MqaZ

## 1. Role split
- Shreekumar: product repo `vaidyaai` (backend, DB, frontend, messaging, auth/security, CI/CD, hosting, metrics, backend side of every integration).
- Suchit: repo `vaidyaai-docintel`, the self-hosted document-intelligence service (image quality, OCR, field extraction, test-name normalising, patient+order match suggestions), plus data access, annotation, evaluation and MLOps.
- The two repos meet only at the docintel contract (section 4).
- Build from scratch; the old repo (github.com/suchitchopade3110-arch/vaidyaa-ai) is reference only.

## 2. The product (PRD, 2026-12-18)
Care-loop tracker for small clinics. Pitch: nothing the doctor asked for gets silently lost.
- Problem 1: missed chronic-care follow-ups (36.2% of 1,046,512 hypertension patients in 15 states missed visits, Jan-Mar 2022).
- Problem 2: test results never closed (lab follow-up gaps 6.8%-62% across 19 studies; patients carry results between providers).
- Reviews and ordered tests become care tasks with due date, owner and closing record; Tamil/English reminders with consent; front-desk queue for late or unmatched items; lab reports matched to the order with staff confirmation; doctor acknowledges and records next step; patient-informed logged; only a human closes.
- Principles: deterministic code decides status, dates, overdue and range highlights; AI only reads documents and drafts message text; no diagnosis, risk score, "normal" label or treatment suggestion; humans close loops; completion not delivery; consent first; everything audited; fit the clinic.
- Roles: Doctor, Staff, Clinic admin, Patient (OTP-gated link only).
- Pilot v1 F1-F12: patient register + consent, review tracker, reminders, call queue, test orders, report intake + matching (F6), doctor acknowledgement (F7), patient informed, overdue results, human-only closure, access + audit, metrics. v2 F13-F16 after pilot (F13 timeline uses ML M6). F17-F19 only if asked.
- Validation: interview 15 Coimbatore clinics; 2-week baseline (register only); 2-week pilot of one loop in up to 3 clinics. Success: more on-time reviews or acknowledged results, no extra staff load, zero wrong-patient links, one clinic willing to continue.
- Stack: Next.js PWA; FastAPI (Python 3.12), Pydantic, SQLAlchemy 2, Alembic; Postgres 16 with RLS; APScheduler; S3-compatible storage with SHA-256; OCR in a separate container; Indian SMS (DLT) + WhatsApp Business; JWT + OTP + Argon2; Docker on an India-region VM; GitHub Actions.
- Key requirements touching ML: FR-11 upload PDF/JPG/PNG up to 20 MB; FR-12 extraction beside the image, low-confidence highlighted; FR-13 no link without staff confirmation, name/age mismatch blocks; FR-14 printed range only, never "normal"; NFR-01 banned-term CI check; NFR-02 wrong-patient protection; NFR-04 pause on any wrong-patient link; NFR-06 no third-party AI on identifiable data; NFR-15 OCR under 20 s per page.

## 3. ML workstream plan (Suchit)
Job: turn a messy lab-report photo or PDF into a correct, staff-confirmed link to the right patient and test order, faster than by hand. Every model suggests; none decides.

Components:
- M1 image quality (blur, glare, cut, skew) -> "retake photo" prompt. Baseline OpenCV; trained MobileNetV3-small (ONNX, CPU).
- M2 OCR English + Tamil. PaddleOCR after deskew/perspective/contrast; native PDF text first; Tesseract fallback; fine-tune only if the gate is missed.
- M3 field extraction: name, age, sex, report date, lab, test rows (name, value, unit, printed range, lab flag). Baseline layout rules + deterministic parsers; trained LiLT-style token classifier. Numbers are always parsed by code, never generated.
- M4 test-name normaliser: dictionary + RapidFuzz, then embeddings. Unknown names shown raw, never guessed.
- M5 patient + order match ranker: rules baseline, then LightGBM/logistic regression with isotonic calibration; abstains when unsure. Hard blocks: sex mismatch or age gap over 5 years never suggested.
- M6 document timeline (v2, F13), after the pilot go decision.
Kept out of models: task status, out-of-range highlight, reminder text, Tamil templates, prescription completeness, anything diagnostic.

Data: synthetic first (~5,000 pages from ~20 templates; ~50,000 name pairs including Tamil script); blank sample formats from 15+ labs; 300-500 real pages from 15+ labs only under written clinic agreement, consent recorded, stored in India, masked for annotators; staff corrections from consenting clinics. No real data to any third-party API. Label Studio self-hosted; 10% double-labelled. Splits by lab, 3-4 labs held out; frozen test set never used for tuning.

Release gates (proposed): M1 catches 95%+ unusable, rejects 10% or fewer usable; M2 CER 3% PDFs / 8% photos; M3 critical fields 95% PDFs / 90% photos, 90%+ of errors flagged, 0.5% or fewer wrong numbers at high confidence; M4 top-1 95%+, zero wrong above threshold; M5 zero wrong-patient suggestions at threshold (hard gate), coverage 70%+; p90 under 20 s per page on CPU.
Release stages: offline gates -> shadow mode during the baseline (staff never see output) -> live with staff confirmation in the pilot, with a per-clinic kill switch. Any wrong-patient link stops that component until fixed.
MLOps: MLflow tracking and registry; per-component semver on every response; promotion by reviewed PR; weekly monitoring (correction rate, match changes, abstain rate, new labs, unknown tests, rejects, latency); weekly retrain; one-page model card per release.

Milestones (31 tasks, each with one goal and one test):
- ML-0 Data access (Validate): annotation guide, test catalogue v0, lab format register + data agreement. Exit: 10+ lab formats, agreement reviewed.
- ML-1 Service skeleton (Foundation): repo + CI, contract schemas, stub service, contract kit, synthetic reports, degradations, name pairs, MLflow + lab splits. Exit: backend CI passes against the stub.
- ML-2 Rule baselines in shadow (Register): M1-M5 baselines, /v1/extract end to end, shadow logging + baseline report. Exit: baseline scores on real pages.
- ML-3 Trained models (Loop features): real-data intake + masking, frozen test set + gate harness, trained M1-M5, model cards. Exit: offline gates passed, no wrong-patient in shadow.
- ML-4 Live with confirmation (Pilot): flags + kill switch, monitoring + stop rule, retrain + promote by PR. Exit: zero wrong-patient links, staff seconds below manual.
- ML-5 (v2): M6 timeline extractor.

## 4. docintel contract (draft, owned by Suchit, to be signed off by Shreekumar)
Separate service on the private network; no DB access; cannot change any task.
- POST /v1/quality {file_key} -> {label: ok|blur|glare|cut|skew, reasons[], model_version}
- POST /v1/extract {file_key, clinic_id} -> ExtractResponse
- POST /v1/match {clinic_id, extracted fields, candidates[] (patients + open orders, same clinic only)} -> {status: suggest|abstain, candidates[{patient_id, order_id, confidence, reasons}], model_version}
- GET /v1/health -> status + loaded model versions + mode per component
ExtractResponse: document_id, model_versions {quality, ocr, extract, normalise}, quality, header {patient_name, age_years, sex, report_date, lab_name; each {value, confidence, page, box}}, tests[{raw_name, code|null, value, unit, printed_range {low, high, text}|null, confidence, page, box}], low_confidence_fields[].
Rules: Pydantic, extra fields forbidden; backend validates every response; no "normal"/"abnormal"/diagnosis anywhere; out-of-range highlight computed in the backend; contract tests in backend CI run against Suchit's stub and recorded responses.

## 5. Who owns what
- Contract: Suchit writes schemas, recordings, stub; Shreekumar signs off and runs the kit in CI.
- File intake: Shreekumar (validation, 20 MB, SHA-256, encrypted storage); docintel reads by file_key, read-only.
- M1-M4: Suchit builds; Shreekumar shows fields beside the image, highlights low confidence, stores edits.
- Matching: docintel ranks or abstains; backend sends clinic-scoped candidates, re-applies hard blocks, requires staff confirmation, keeps the audited reversible link.
- Range highlight: backend only.
- Banned-term check: each repo runs it on its own strings; lab-printed text excluded.
- Flags: Suchit's per-clinic per-component off/shadow/live + kill switch; Shreekumar's per-clinic pilot pause calls it.
- Monitoring: Suchit's weekly ML report and M5 stop rule; Shreekumar provides the correction export and wrong-patient reversal event.
- Hosting: Suchit ships the CPU Docker image + health endpoint; Shreekumar runs it on the India VM.
- Real data: Suchit (lab formats, agreements, masking, annotation); Shreekumar helps with clinic introductions.

## 6. Handoffs
1. Signed-off contract + JSON Schemas: Suchit -> Shreekumar, by his Phase 0 freeze (ML T1.2).
2. Stub server + recorded responses, replacing his own week-2 stub: Suchit -> Shreekumar, his week 2 (T1.3, T1.4).
3. Synthetic reports + ground truth for backend dev and UI tests: Suchit -> Shreekumar, his Phase 2 (T1.5).
4. model_versions stored on documents and confirmed matches: Shreekumar, before shadow mode (T2.8).
5. Export of staff-confirmed fields and matches by document_id: Shreekumar -> Suchit, before shadow mode (T2.8).
6. Live /v1/quality and /v1/extract: Suchit -> Shreekumar, his Phase 3 (F6) (T2.7).
7. Wrong-patient reversal webhook + weekly correction export: Shreekumar -> Suchit, before the pilot (T4.2).
8. Kill switch + per-clinic flags: Suchit -> Shreekumar, before the pilot (T4.1).

## 7. Conflicts to settle together (recommendation in brackets)
1. Endpoint names: his `POST /ocr/extract` vs `/v1/quality`, `/v1/extract`, `/v1/match`, `/v1/health`. [Keep /v1/*; quality must run before extraction so staff can retake.]
2. Where matching lives: his deterministic backend matching vs ML M5 in docintel. [Both: docintel suggests or abstains from the backend's candidate list; backend repeats hard blocks and requires confirmation.]
3. Response shape: his `age_or_dob`, `results[]` vs `age_years`, `tests[]`, `quality`, `model_versions`, `low_confidence_fields`. [Use the ML schema; add optional `dob`.]
4. Who writes the stub: both plans have one. [Suchit's T1.3/T1.4 stub only; backend imports it.]
5. Sample reports: he asked for ~30 anonymised real reports. [Use synthetic reports (T1.5) for backend work; real pages stay on the India server, used in shadow mode only.]
6. Banned-term scope: both exclude lab-printed text. [Agreed; also drop the old parser's `flag="NORMAL"` default when porting it.]
7. Old repo OCR code: `ocr_service.py` and `lab_report_column_parser.py` are Suchit's starting points. [Port into ML T2.2/T2.4 with tests; remove layout bounds hard-coded for one lab.]
8. Storage access: docintel reads by file_key. [Read-only bucket credentials for docintel rather than sending bytes.]
9. Dates: [Asia/Kolkata on both sides; backend passes "today"; docintel flags future report dates against the same date.]
10. One report per order (his gap 8): [M5 matches one report to one open order; multi-order reports abstain until decided.]

## 8. Current progress (2026-12-18)
- ML plan and task prompts written (link above). Suchit's coding session runs the plan task by task, tracked in `docs/PROGRESS.md`.
- ML T1.1 Done: `vaidyaai-docintel` skeleton, CI (ruff, mypy strict, pytest, forbidden-terms check, gitleaks), Makefile; CI green. Work is on branch `claude/pensive-gauss-8k4k2u`, one commit per task, one PR per milestone.
- Next ML tasks: T0.1 annotation guide, T0.2 test catalogue, then T1.2 contract schemas (needs the conflicts above settled first).
- Shreekumar: non-ML build plan and old repo audit written; repo `vaidyaai` not yet created.

## 9. Open decisions
1. The ten conflicts in section 7 (one joint meeting, before ML T1.2 and his contract freeze).
2. Which loop first per clinic (after interviews).
3. Messaging provider and who pays (blocks DLT/WABA applications).
4. Hosting provider (India region; must also run the docintel container, CPU only).
5. Status-engine gaps listed in Shreekumar's file.
6. Which labs and clinics share sample reports, and under what written terms; ethics/data committee review at college.
7. GPU source for fine-tuning (college lab or cloud credits).
8. Whether Tamil OCR is needed in v1, or nearly all Coimbatore lab reports print in English.
9. Test-name standard for the catalogue later (e.g. LOINC).
10. Who reviews Tamil strings and the DPDP checklist.

## 10. Caveats
- Gate thresholds and dataset sizes are proposals, to be fixed after the first real sample.
- PRD figures come from the Clinic Automation Evidence Research Report (18 Dec 2026), not re-verified here.
- Model and dataset licences (LiLT weights, FUNSD, CORD, SROIE) must be checked before use; only MIT/Apache-2.0/BSD allowed.
