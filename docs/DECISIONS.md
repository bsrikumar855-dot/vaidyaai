# VaidyaAI: agreed decisions after the backend/ML exchange (2026-12-18)

Status: Shreekumar and Suchit agree on everything below except where marked OPEN. Tags: [Certain] / [Likely] / [Guessing].

## 1. Decisions

| # | Decision |
|---|---|
| D1 | NFR-06 is amended (draft in section 3). Separate, recorded "model improvement" consent purpose, own notice version, per-clinic written agreement, masked data, India-only, deletable on withdrawal. Only after DPDP review. |
| D2 | Shadow-mode evaluation counts as use beyond the care loop and needs the same consent (Suchit's addition; I accept). Until D1 is signed: no real data to training or evaluation. ML builds and measures on synthetic data and blank lab formats; only rule baselines can go live. |
| D3 | Contract v1 changes: `file_url` (presigned GET, ~5 min) + `sha256` instead of `file_key`; required `mode` (off/shadow/live) on every call; optional `dob`; candidates carry `phone_match`; no `lab_flag`. |
| D4 | docintel fetch guards: allowed bucket host only, never log the URL, verify SHA-256, enforce 20 MB. |
| D5 | Backend owns per-clinic, per-component mode and sends it. docintel keeps a global kill switch only. A clinic pause = one audited backend write. |
| D6 | Matching in both places. Backend builds clinic-scoped candidates, applies hard blocks **before** any list cap, then docintel ranks or abstains. docintel enforces the same or stricter blocks; a contract test proves it. Backend config is the source of truth. Add sex-mismatch to the PRD as a hard block. |
| D7 | Backend compares phone numbers itself and sends `phone_match` true/false per candidate; docintel never sees phone numbers. |
| D8 | Shadow log lives in the backend (`documents.shadow`, `model_versions`, corrections table, match records with candidates/confidence/version/reversal reason). |
| D9 | Reversal event to docintel carries IDs and version only. |
| D10 | Tamil OCR in v1: decide from interview samples. CPU benchmark on the target VM class at ML T2.7, rough early figure after the OCR wrapper (T2.2). |

## 2. My additions (small)

1. **`phone_match` is a ranking hint, not a block.** [Likely] In Indian clinics, family members often share one phone, so a matching phone does not identify the patient and a non-match must not exclude one. Backend sends the boolean; hard blocks stay name/age/sex based.
2. **Consent gating for shadow.** Backend only calls docintel in `shadow` mode for a document whose patient has an active `model_improvement` consent row and whose clinic has the signed agreement flag. Otherwise it skips shadow (live mode for the care loop is unaffected). Withdrawal removes that patient's data from the training/evaluation export on the next run.
3. **Three separate data uses, three separate switches:** care-loop processing (live), shadow evaluation, training export. Each is gated independently and audited.
4. **Timeline risk.** [Guessing] DPDP review + clinic written agreements + consent notice may not finish before the pilot. The product must work fully without docintel (manual match, rule-baseline-only), so the pilot can proceed even if no model ever goes live. Don't let D1 block the Phase 2 register build.
5. **Hard-block thresholds** (age gap, sex) need numbers in the PRD (Suchit proposed 5 years). Specify how age is computed when only `age_years` or DOB is present, and as of which date (report date vs today).

## 3. Draft amended NFR-06 (for both to review; needs DPDP/legal review before use)

> NFR-06. Patient data is processed only for the clinic's care loop, except where a clinic has signed a written model-improvement agreement and the patient has given separate, recorded, purpose-bound consent ("model improvement") against a versioned notice. Under that consent, masked data may be used to evaluate and train VaidyaAI's document-reading models. Such data stays in India, is never sent to a third-party AI service, and is deleted from training and evaluation sets when consent is withdrawn. No identifiable patient data is used for model training or evaluation without both the clinic agreement and the patient's consent.

Related PRD edits: new consent purpose `model_improvement` in FR-02/consents; sex-mismatch hard block in FR-13/NFR-02; contract in the system architecture section; new `documents` columns and corrections table in the data model (now 14 tables).

## 4. Effect on plans

**ML plan (Suchit)**
- T0.1, T1.2, T1.3: contract/label/schema changes per D3.
- T3.1, real-data shadow mode, T4.3 weekly retrain: wait for D1/D2. ML-2 exit becomes baseline scores on blank formats + synthetic.
- T2.8, T4.1: shadow log moves to backend; T4.1 shrinks to honouring `mode` + global kill switch.
- T4.2: backend switches matching off for the clinic; docintel receives the reversal event.

**Backend plan (me)**
- Phase 0: jointly frozen contract (his T1.2), no stub of my own; contract kit in CI.
- Phase 2: minimal intake + hidden shadow slice (gated by D2 consent logic), new columns/tables, consent purpose `model_improvement`.
- Phase 3: F6 UI, mode plumbing, presigned URL issuance with audit, `phone_match` computation, hard blocks before cap, contract tests against the stub.
- Phase 4/5: kill-switch/pause wiring, reversal event, correction export honouring consent/withdrawal.

## 5. Still OPEN
1. Final wording of NFR-06 (both) + DPDP review (a qualified person).
2. Which labs/clinics share sample reports, under what written terms; college ethics/data committee.
3. Which loop first per clinic (after interviews).
4. Messaging provider and who pays (blocks DLT/WABA applications).
5. Hosting provider, sized for the docintel CPU image.
6. Status-engine gaps (my plan section 5).
7. GPU source for fine-tuning; test-name standard (e.g. LOINC); who reviews Tamil strings and the DPDP checklist.
8. New repo name (assumed `vaidyaai`).

## 6. Next actions
- Shreekumar: tell Suchit "agreed" with the additions in section 2; create `vaidyaai` repo; submit DLT/WABA applications; draft the Phase 2 migration (14 tables) and consent-gating tests.
- Suchit: update the ML plan (T0.1, T1.2, T1.3, T2.8, T4.1, T4.2) after both confirm.
- Both: agree NFR-06 wording, then take it to a DPDP reviewer.
