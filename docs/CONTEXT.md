# VaidyaAI: whole project context (paste into any new session)

As of 2026-12-18 ~14:55 IST. Tags: [Certain] stated in a source, [Likely] inference, [Guessing] needs checking. Supersedes VaidyaAI-CONTEXT.md; ML detail is in docs/ML-CONTEXT.md.

## 1. Team and split
- Shreekumar B (AIDS-D, 714025243206): owns everything except the model. Product repo `vaidyaai` (backend, DB, frontend, messaging, auth/security, CI/CD, hosting, metrics, backend side of every integration). Not yet on GitHub.
- Suchit Sachin Chopade (AIDS-D, 714025243218): owns the ML workstream. Repo `Medical-Intelligence` (github.com/suchitchopade3110-arch/Medical-Intelligence; the ML docs call it `vaidyaai-docintel`), a self-hosted document-intelligence service (image quality, OCR, field extraction, test-name normalising, patient+order match suggestions), plus data, annotation, evaluation, MLOps.
- Sri Shakthi Institute of Engineering and Technology, Coimbatore. Build from scratch; the old repo `suchitchopade3110-arch/vaidyaa-ai` is reference only.
- The two repos meet only at the docintel contract (section 5). Suchit's full ML plan: https://claude.ai/artifact/JZjQXmMMcTugUpTU27MqaZ. The original PRD artifact (3dmJsbHSYQ88jr1VpEJTwJ) was not readable from my side; the PRD text was pasted instead.

## 2. The product (PRD dated 2026-12-18)
Clinic care-loop tracker for small clinics. Pitch: nothing the doctor asked for gets silently lost.
- Problem 1: missed chronic-care follow-ups (36.2% of 1,046,512 hypertension patients in 15 states missed visits, Jan-Mar 2022). Problem 2: test results never closed (lab follow-up gaps 6.8%-62% across 19 studies; patients carry results between providers). Figures come from the "Clinic Automation Evidence Research Report (18 Dec 2026)"; not re-verified by me.
- Flow: doctor/staff record a review date or ordered tests (under 30 s) -> task with due date, owner -> nightly recalculation -> Tamil/English reminder with consent -> staff morning queue of overdue items -> report upload/photo, OCR suggests the order, staff confirm -> doctor acknowledges and records next step -> staff log patient informed -> a human closes with a reason. Metrics page shows loops closed on time.
- Principles (non-negotiable): deterministic code decides status/dates/overdue/range highlights; AI only reads documents and drafts message text, humans approve; no diagnosis, risk score, "normal" label or treatment suggestion; humans close loops (no auto-close); completion not delivery; consent first; everything audited; fit the clinic (no EMR/billing replacement).
- Roles: Doctor, Staff, Clinic admin, Patient (OTP-gated secure link only).
- Pilot v1 features F1-F12: patient register + consent; review tracker; reminders; staff call queue; test order register; report intake + matching (F6); doctor acknowledgement (F7); patient informed (F8); overdue results; human-only closure; access control + audit; pilot metrics. v2 after pilot: F13-F16 (timeline, instruction sheet, referrals, prescription completeness). Only if asked: F17-F19.
- Non-goals: diagnosis, image interpretation, labelling any result normal/benign, auto-closing clinical tasks, billing/inventory/EMR, ambient scribing, insurance claims.
- Requirements: FR-01..FR-22 and NFR-01..NFR-20 (key ones: FR-02 consent per channel and withdrawal within 1 min; FR-11 PDF/JPG/PNG up to 20 MB; FR-13 no link without staff confirmation, name/age mismatch blocks; FR-14 printed range only, never "normal"; FR-16 investigation cannot close as completed until patient informed; FR-17 secure link 7 days + OTP; FR-20/NFR-11 clinic isolation tested per endpoint; FR-21/NFR-12 append-only audit; NFR-01 banned-term CI check; NFR-04 pause on any wrong-patient link; NFR-06 see D1 below; NFR-15 pages under 2 s on 4G, OCR under 20 s/page; NFR-19 90%+ coverage on status rules and access checks).
- Validation: interview 15 Coimbatore clinics; 2-week baseline (register only); 2-week pilot of one loop in up to 3 clinics. Success: more on-time reviews/acknowledged results, no extra staff workload, zero wrong-patient links, at least one clinic willing to continue. Stop rules: existing software already solves it, gap is transport/cost, staff workload rises, or nobody will pay.
- Stack: Next.js + React + TS + Tailwind PWA; FastAPI (Python 3.12), Pydantic, SQLAlchemy 2, Alembic; PostgreSQL 16 with RLS; APScheduler; S3-compatible storage with SHA-256; OCR in a separate container; Indian SMS (DLT) + WhatsApp Business; JWT + phone OTP + Argon2; Docker on an India-region VM; GitHub Actions. 13 tables in the PRD (14 after our additions).

## 3. ML workstream (Suchit) in brief
Job: turn a messy lab-report photo/PDF into a staff-confirmed link to the right patient and order. Every model suggests; none decides.
M1 image quality -> M2 OCR (English + Tamil, PaddleOCR, native PDF text first, Tesseract fallback) -> M3 field extraction (layout rules + deterministic parsers, then a LiLT-style token classifier; numbers always parsed by code) -> M4 test-name normaliser (dictionary + RapidFuzz, then embeddings) -> M5 patient+order match ranker (rules, then LightGBM with calibration; abstains when unsure; hard blocks: sex mismatch or age gap over 5 years) -> M6 timeline (v2).
Data: synthetic first; real pages only under written clinic agreement, masked, India-only; Label Studio; splits by lab. Proposed gates: M5 zero wrong-patient suggestions (hard gate), p90 under 20 s/page on CPU, etc. Stages: offline gates -> shadow -> live with staff confirmation, per-clinic kill switch. MLOps: MLflow, per-component semver, model cards. Milestones ML-0..ML-5 (31 tasks).
Licence rule: MIT/Apache-2.0/BSD only (LayoutLMv3 weights excluded).

## 4. Agreed decisions between Shreekumar and Suchit (docs/DECISIONS.md)
- D1: amend NFR-06 (it says patient data is "never" used for model training). Separate recorded "model improvement" consent per patient + written clinic agreement, masked data, India-only, deletable on withdrawal, only after DPDP review. Draft wording is in the decisions file and needs legal review.
- D2: shadow-mode evaluation counts as use beyond the care loop and needs that consent. Until D1 is signed: no real data to training or evaluation; ML works on synthetic data and blank lab formats; only rule baselines can go live.
- D3: contract changes: `file_url` (presigned GET, ~5 min) + `sha256` instead of `file_key`; required `mode` (off/shadow/live) on every call; optional `dob`; candidates carry `phone_match`; no `lab_flag`.
- D4: docintel fetch guards: allowed bucket host only, never log the URL, verify SHA-256, enforce 20 MB.
- D5: backend owns per-clinic per-component mode; docintel keeps a global kill switch only; a clinic pause is one audited backend write.
- D6: matching in both places; backend applies hard blocks before any candidate cap, docintel enforces the same or stricter (contract test); backend config is the source of truth; add sex-mismatch block to the PRD.
- D7: backend compares phones and sends `phone_match` (ranking hint, not a block; family members may share phones); docintel never sees phone numbers.
- D8: shadow log, `model_versions`, corrections table and match records live in the backend.
- D9: wrong-patient reversal event to docintel carries IDs and version only.
- D10: Tamil OCR in v1 decided from interview samples; CPU benchmark on the target VM at ML T2.7.
- My additions: consent-gate shadow calls on the patient's `model_improvement` consent; three separate switches (care-loop, shadow evaluation, training export); the product must work fully without docintel; specify hard-block numbers and age computation in the PRD.

## 5. docintel contract (draft; Suchit writes schemas at his T1.2, I sign off and run the contract kit in CI)
Private network, no DB access, cannot change any task. `POST /v1/quality`, `/v1/extract`, `/v1/match`, `GET /v1/health`. ExtractResponse: document_id, model_versions, quality, header {patient_name, age_years, sex, report_date, lab_name, optional dob; each with value, confidence, page, box}, tests[{raw_name, code|null, value, unit, printed_range, confidence, page, box}], low_confidence_fields. Pydantic, extra fields forbidden; backend validates every response; range highlight computed only in the backend; no interpretive words anywhere.

## 6. Status engine rules (my side; PRD table plus resolved gaps)
Time-based: review scheduled -> due (today >= due_from) -> overdue (today > due_to); investigation scheduled -> awaiting_report (today > expected_by and no confirmed document). Event-based: document match confirmed -> report_received (investigation only); doctor acknowledges with next step -> awaiting_patient_inform; staff log patient informed; human closes with reason (completed, transferred, declined, deceased, entered_in_error); reopen by doctor/admin restores `status_before_close`. FR-16: completed requires patient informed; other reasons always allowed. Wrong-patient reversal reverts the status and clears acknowledgement. "Review visit" next step creates a review task in the same transaction. Dates in Asia/Kolkata, "today" passed in. Open questions: early completion of a review before due_from; a document arriving after acknowledgement; which tasks staff may close; multi-test/partial reports (one report per order assumed).

## 7. Old repos
- `vaidyaa-ai` (old diagnostic platform: multi-modal AI, imaging, RAG, Groq, Celery; a scaffold with many stubs, 2% CI coverage floor). ~80% dropped. Port with edits: file validator, retry/errors/logging, correlation-ID/timeout/max-body middleware. Suchit's OCR base: PaddleOCR service and lab parser (remove `flag="NORMAL"` default and one-lab layout bounds). Rewrite: auth, tenancy, consent, audit, CI, compose. Reference only: QR share tokens, sign-off. Details in VaidyaAI-Old-Repo-Audit.md.
- `Medical-Intelligence` (Suchit's new docintel repo; 53 files; uv, Python 3.12, ruff, mypy, pytest, forbidden-terms check, gitleaks). Done: T0.1 annotation guide + Label Studio config, T0.2 test catalogue (49 tests), T0.3 lab register, T1.1 skeleton; PR #1 open. ML-0 exit check NOT met: 0 of 10 real lab formats (3 FAKE placeholders) and the data-agreement template review line is blank. Contract (T1.2) not started. Still contains `lab_flag` in the annotation guide, label config, schema, a fixture and a test (D3 says remove) and `file_key` in the plan; the data agreement template does not yet cover D1.

## 8. Direction question (open)
You asked for "the same outcome as the old repo" (a diagnostic/prediction platform) and answered "both" to care-loop vs diagnostic. My interpretation, NOT yet agreed with Suchit: two tracks. (1) Care-loop pilot first, as agreed. (2) Intelligence/prediction track as a separate service with its own contract, output rules and labelled screen, off by default per clinic, never able to change task status; research/demo on synthetic or public data until the pilot go decision; then its own PRD, regulatory review (software supporting diagnosis may count as a medical device in India [Likely]; get proper advice) and evaluation gates. Needs: scoped PRD amendment to non-goals/"no clinical judgement", NFR-06 extended to imaging data, a decision record. If "both" meant shipping both in the pilot, the advice changes (I'd push back: two part-time students, the pilot would slip, regulatory risk).

## 9. What exists on disk (my workspace) and what you have
Files sent to you: VaidyaAI-Non-ML-Build-Plan.md, VaidyaAI-Old-Repo-Audit.md, VaidyaAI-CONTEXT.md, VaidyaAI-Backend-Positions.md, VaidyaAI-Agreed-Decisions.md, AGENTS.md, CODEX-KICKOFF.md, CLAUDE-CODE-PROMPTS.md, this file.
Built in my workspace but not delivered/pushed: `/home/claude/vaidyaai` with T0.1 done and committed (FastAPI /healthz, uv, ruff/mypy strict, 15 tests passing, banned-terms check with reasoned allow-list, compose, CI file, docs). CI has never run. T0.2 (status engine) not started. No web skeleton yet.

## 10. Build plan (backend)
Phase 0 repo/CI/contract freeze and messaging applications -> 1 auth, RLS, consent, audit -> 2 register slice (F1, F2, F5, F9, F10) + minimal intake and hidden shadow slice (gated on consent) -> 3 loop features (F3, F4, F6, F7, F8, F12) -> 4 hardening (OWASP, backup restore drill, DPDP review, Tamil review) -> 5 pilot. Weeks are guesses. Prompts for Codex and Claude Code are in the kickoff files.

## 11. Human work that runs in parallel (the real critical path)
1. DLT registration + WhatsApp Business API applications (provider and payer undecided).
2. Recruit 15 Coimbatore clinics, run interviews, baseline counts (validation gate).
3. Collect 10 real lab formats for Suchit's ML-0 exit; clinic introductions.
4. Agree NFR-06 wording; get a qualified DPDP review; fix the data-agreement template.
5. Decide: which loop first, hosting provider, repo name, GPU source, test-name standard (e.g. LOINC), who reviews Tamil strings.
6. Review coding-agent output; read its open-questions list.
Offered, not yet written: clinic interview kit (script, counting sheet, competitor comparison), clinic pitch + English/Tamil consent notice draft, DLT/WABA checklist, DPDP checklist.

## 12. Caveats
Gate thresholds and dataset sizes are proposals. I am not a lawyer; DPDP and CDSCO points need qualified review. PRD figures unverified. Nothing here was run in CI.
