> Note: `docs/DECISIONS.md` supersedes this plan wherever they differ (14 tables, `/v1/*` contract with `file_url` + `sha256` + `mode`, matching in both places, Suchit's stub).

# VaidyaAI: Non-ML Build Plan (Shreekumar)

Scope: everything in the PRD except the model workstream (Suchit). The only ML component in Pilot v1 is the OCR/matching suggestion service. Everything else is deterministic code and is mine.

## 1. Ownership split

| Area | Owner | Notes |
|---|---|---|
| FastAPI backend, status engine, scheduler | Shreekumar | F1-F5, F7-F12 |
| Postgres schema, RLS, migrations, audit log | Shreekumar | 13 tables |
| Next.js PWA, all 9 screens, Tamil/English UI | Shreekumar | mobile-first |
| Messaging (SMS/WhatsApp), webhooks, consent | Shreekumar | DLT + WABA applications start week 1 |
| Auth, security, CI/CD, hosting, backups | Shreekumar | |
| File storage, upload pipeline, secure patient link | Shreekumar | |
| Metrics page and queries | Shreekumar | |
| OCR service (extract + suggest match) | Suchit | I build the integration, stubs and review UI |

## 2. Interface contract with the model (freeze this first)

OCR runs in its own container. The backend calls it; it never writes to the DB and never decides anything.

```
POST /ocr/extract            (multipart: file)
-> 200 {
  "doc_sha256": "...",
  "pages": [{
    "page": 1,
    "patient_name": {"value": "...", "confidence": 0.0-1.0, "bbox": [x,y,w,h]},
    "age_or_dob":   {"value": "...", "confidence": ..., "bbox": [...]},
    "report_date":  {"value": "YYYY-MM-DD", "confidence": ..., "bbox": [...]},
    "lab_name":     {...},
    "results": [{"test_name": "...", "value": "...", "unit": "...",
                 "printed_range": "..."|null, "confidence": ..., "bbox": [...]}]
  }],
  "engine": "paddleocr|tesseract", "version": "...", "elapsed_ms": 0
}
-> 422 unreadable | 504 timeout
```

Rules:
- Matching (document -> patient/order candidates) is done in my backend with deterministic fuzzy matching (phone/name/age/date vs open orders), using OCR fields as input. Keeps the "deterministic decides, AI suggests" boundary. Ask Suchit to own extraction quality only.
- Stub service returning fixture JSON ships in week 2 so the UI and matching are not blocked.
- Latency budget: under 20 s/page (NFR-15). Backend treats timeout as "manual match only".
- Need from Suchit: a labelled set of ~30 sample reports (anonymised) for the matching tests.

## 3. Repo layout

```
vaidyaai/
  apps/web/            Next.js + TS + Tailwind, PWA, i18n (en, ta)
  apps/api/            FastAPI, SQLAlchemy 2, Alembic
    app/domain/status_engine.py     # pure functions, no I/O
    app/domain/matching.py          # deterministic candidate scoring
    app/api/v1/...
    app/services/{messaging,storage,ocr_client,audit}.py
    app/jobs/nightly.py
  services/ocr/        (Suchit) container + stub
  infra/               docker-compose, Terraform/scripts, backup scripts
  .github/workflows/   ci.yml
  docs/                PRD, ADRs, DPDP checklist, runbook
```

## 4. Build order (matches PRD delivery plan)

Assume part-time, ~2 devs. Estimates are my guesses [Guessing]; recalibrate after phase 2.

| Phase | Deliverables | Gate |
|---|---|---|
| 0. Week 1 | Repo, CI (ruff, mypy, pytest, ESLint, Playwright, gitleaks), docker-compose, DB up. **Apply for DLT registration + WhatsApp Business API now** (longest lead time). Freeze OCR contract. | CI green on empty app |
| 1. Weeks 1-2 | Auth (password + OTP, Argon2, JWT 15m/7d, lockout), roles, clinic RLS, consents, append-only audit (no UPDATE/DELETE grant) | Per-endpoint isolation tests pass |
| 2. Weeks 2-4 | **Register slice**: F1 patients, F2 review tracker, F5 orders, F9 overdue views, F10 closure, status engine + nightly job. Screens: Login, Today, Patient profile, Visit quick-entry, Overdue results | Enough to run the 2-week baseline |
| 3. Weeks 4-7 | F3 reminders, F4 call queue, F6 report inbox + matching, F7 results-to-review, F8 informed + secure link, F12 metrics, Templates/Settings | Built while baseline runs |
| 4. Hardening | OWASP pass, backup restore test, DPDP review, Tamil strings review, load check on 4G | Release blockers (NFR-01, 02, 05, 11, 12) all green |
| 5. Pilot | Deploy, onboard up to 3 clinics, daily monitoring, pause-rule runbook | Go/stop decision |

## 5. Status engine (build this first, test it hardest)

Pure module, no I/O: `next_status(task, today, events) -> status`. Called by API writes and the nightly job. Table-driven tests, one case per row of the PRD table plus the gaps below.

Gaps in the PRD table that I need decided before coding [Certain these are ambiguities]:
1. "any open -> report_received" on match is too broad. Restrict to investigation tasks in scheduled/awaiting_report. Matching a report to a review task must be rejected.
2. "closed -> previous status" needs a stored `status_before_close` column (not in the data model). Add it.
3. FR-16 says an investigation cannot close as "completed" until patient-informed is logged, but reasons like transferred/declined/deceased/entered-in-error must still be allowed. Encode as a rule per close_reason.
4. Reviews don't have `awaiting_*` states, so "unclosed results" in the call queue (FR-07) come from investigation tasks in awaiting_patient_inform. Define the sort/priority across both types.
5. Recurring tasks (FR-04): next task is created on completion, flagged for doctor confirmation. Define what "flagged" means in status terms (suggest a `pending_confirmation` flag, not a status).
6. Timezone: all date logic in clinic timezone (Asia/Kolkata), not UTC. "Today" is passed in, never read inside the engine.
7. Doctor acknowledgement with next step "review visit" creates a review task. Make it transactional with the status change.
8. Multiple tests per order and partial reports: PRD assumes one report per order. Decide: one document closes the order, or per-test tracking. Recommend one-document-per-order for pilot, multiple documents allowed to attach, doctor acknowledges each.

## 6. Backend notes

- Clinic scope comes from the JWT only. Set `app.clinic_id` via `SET LOCAL` per request/transaction; RLS policies on every table with clinic_id. With connection pooling, never use session-level SET. [Likely the most common RLS bug; test it.]
- App DB role has no BYPASSRLS, no UPDATE/DELETE on audit_log. Migrations run as a separate role.
- Audit writes happen in the same transaction as the change. Reads of patient data are audited too (FR-21), so use a dependency/middleware, not per-handler calls. Expect high write volume; keep rows small, `before/after` only on changes.
- Uploads: validate magic bytes and 20 MB cap, store original unchanged with SHA-256, SSE bucket, serve via authenticated proxy or short-lived presigned URL. Strip nothing from the original; thumbnails are derivatives.
- Messaging: outbox table pattern. Scheduler writes `messages` rows (status=queued) with an idempotency key `(task_id, template_id, due_window)`; a sender worker sends and retries. Consent check happens at send time too, not only at queue time (withdrawal within 1 minute, FR-02). Failed sends surface in the staff queue (NFR-17).
- STOP handling: webhook verifies provider signature, maps inbound number to patient, writes consent withdrawal, audits. Test with replayed/duplicate webhooks.
- Secure link: random 256-bit token, hashed in DB, 7-day expiry, OTP to registered phone, rate-limited, every open audited, shows only the signed note.
- Scheduler: APScheduler in-process is fine for pilot, but run exactly one scheduler instance (leader flag or advisory lock) or nightly jobs double-fire when you scale to 2 containers.

## 7. Safety/compliance as code

- NFR-01 CI check: scan UI strings, i18n files, templates and API schemas for banned terms (diagnosis, risk, normal, benign, etc.). **Exclude lab-printed text and user-typed content** or it will fail on real reports. Scope is our own strings only.
- Reference-range highlight (FR-14): compare only when a printed range parses cleanly to numeric bounds; otherwise show "range not available". Never infer a range.
- Wrong-patient block (NFR-02): name/age mismatch is a hard block requiring explicit override with reason, audited. Reversible match endpoint. Pause-rule runbook (NFR-04) as a feature flag per clinic that disables matching and reminders.
- DPDP checklist doc: consent notice versioning, purpose binding, retention/deletion, export, breach procedure. Needs a person to review before the pilot (NFR-08); I can't certify compliance. [Certain]

## 8. Frontend notes

- Mobile-first, 5-inch screens, large tap targets, PWA install, i18n from day one (English + Tamil; Tamil strings need a native reviewer).
- Today screen is the product. Performance budget: under 2 s on 4G. Server-render list pages, minimal JS.
- Visit quick-entry: under 30 s. Presets for review windows (2w, 4w, 3m) and common test lists per clinic.
- Report inbox: side-by-side image and suggested match, two-click confirm, low-confidence fields highlighted.
- Playwright E2E for the two loops end to end.

## 9. Test plan (acceptance criteria drive it)

- Unit: status engine (every transition and illegal transition), matching scorer, range parser, consent gating, close-reason rules.
- Integration: per-endpoint clinic isolation (parametrised over all routes, two tenants), audit immutability (attempt UPDATE/DELETE as app role must fail), webhook idempotency, nightly job idempotency (run twice, same result).
- E2E: review loop (create -> reminder -> overdue -> call -> reschedule -> close); result loop (order -> overdue -> upload -> confirm -> acknowledge -> inform -> close).
- Metrics: FR-22 numbers equal a direct SQL query on seeded data.
- Coverage gate: 90%+ on status engine and access checks (NFR-19).
- Seed script with two clinics, 50 patients, fixtures for every status.

## 10. Infra

- Docker on an India-region VM (e.g. Mumbai/Hyderabad region), managed Postgres 16, S3-compatible bucket, TLS via reverse proxy, secrets in env/secret manager.
- Nightly encrypted backups; **do one restore drill before pilot** (NFR-16).
- Structured logs with no patient names (NFR-20); error alerting; `/healthz` and uptime check.
- Staging environment mirrors prod; no real patient data outside prod.

## 11. Decisions needed from you/Suchit this week

1. Which loop ships first in Register phase (PRD says decided after interviews; I'd build both loops' data model now and gate UI by flag).
2. Messaging provider and who pays (blocks DLT/WABA applications).
3. Hosting provider.
4. Status-engine gaps in section 5 (especially #1, #3, #8).
5. OCR contract sign-off and sample reports from Suchit.
6. Who reviews Tamil strings and the DPDP checklist.

## 12. Immediate next steps (first 3 days)

1. Create repo and CI, with a failing-then-passing smoke test.
2. Submit DLT and WhatsApp Business applications.
3. Write status engine + tests from the PRD table with the fixes in section 5.
4. Postgres schema + RLS migrations + isolation test harness.
5. Stub OCR service and contract tests.
