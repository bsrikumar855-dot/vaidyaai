# AGENTS.md: vaidyaai (product repo, backend + web)

## What this is
Clinic care-loop tracker for small Indian clinics. Reviews and ordered tests become care tasks with a due date, owner and closing record. Humans close every loop. Read `docs/CONTEXT.md` (full context) and `docs/DECISIONS.md` (agreed decisions) before any task.
Sibling repo `Medical-Intelligence` (github.com/suchitchopade3110-arch/Medical-Intelligence, the docintel service, owned by Suchit) does OCR/extraction/match suggestions. The two meet only at the docintel contract in `contracts/`.

## Non-negotiable rules
1. Deterministic code decides task status, due dates, overdue flags and range highlights. Never model output.
2. All status changes go through `app/domain/status_engine.py`. No other code writes `care_tasks.status`.
3. No diagnosis, risk score, "normal"/"abnormal"/"benign" or treatment suggestion in any UI string, template, API schema or export. CI enforces this on our own strings (lab-printed and user-typed text are excluded).
4. Nothing auto-closes. Only a logged-in user closes a task, with a reason.
5. Consent first: no message without an active consent row for that channel and purpose, checked at queue time and send time.
6. Every read of patient data and every change is audited in the same transaction. The app DB role has no UPDATE/DELETE on `audit_log`.
7. Clinic isolation: `clinic_id` comes from the JWT only; Postgres RLS on every patient-related table; `SET LOCAL` per transaction; app role has no BYPASSRLS. Test every endpoint with two tenants.
8. docintel suggests, backend decides. Backend applies hard blocks before any candidate cap and requires staff confirmation for every report match.
9. Dates use Asia/Kolkata. "Today" is passed into the status engine, never read inside it.
10. No secrets in git. No patient names in logs. No third-party AI receives identifiable data.
11. A requirement is done only when a test would fail without it. Do not leave stubs that look enforced. Mark unfinished work with `TODO(<ID>)` and list it in `docs/PROGRESS.md`.

## Stack
Python 3.12 managed with `uv`, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL 16 (RLS), APScheduler, pytest, ruff, mypy (strict). Next.js + React + TypeScript + Tailwind PWA, ESLint, Playwright. Docker Compose for local dev. Look up current library docs before using an API you are not sure of; do not guess versions.

## Workflow
- One task per branch/commit, focused diffs. Commit prefixes: feat, fix, refactor, perf, test, docs, chore.
- Before committing run: `make check` (ruff, mypy, pytest, banned terms) and, in `web/`, `npm run lint && npm run build`.
- Do not modify deployment config or secrets unless the task says so.
- New dependency needs a one-line reason in the PR.
- Every PR states: what changed, why, how it was verified (paste real command output), risks.
- Verify claims against repo state. Do not report a task done unless the tests ran and passed in this session.

## Layout
```
app/domain/      pure logic: status_engine, matching (hard blocks, candidates), range parser
app/api/v1/      routes (clinic scope from token)
app/services/    messaging, storage, docintel_client, audit
app/jobs/        nightly job, sender worker
alembic/         migrations
contracts/       docintel JSON Schemas + recorded responses (from Suchit)
web/             Next.js PWA
tests/           unit, integration (two-tenant isolation), e2e
docs/            CONTEXT.md, DECISIONS.md, PROGRESS.md, DPDP-checklist.md
```

## Scope guard
This repo is the care-loop product only. Do not write diagnostic, prediction, risk-scoring or clinical-interpretation code, imaging models or LLM clinical text. A separate intelligence track may follow the pilot go decision; it is not part of this repo now. If a task seems to need it, stop and ask.

## Banned words in our own user-facing strings (CI-enforced, same list as the docintel repo)
normal, abnormal, benign, diagnosis, diagnose, risk score, interpretation. Case-insensitive, word-boundary. Allow-list entries need path, term and a written reason. Never edit this list or the allow-list to make a check pass.

## Reading order for a new session
1. docs/CONTEXT.md (whole project). 2. docs/DECISIONS.md (agreed with Suchit). 3. docs/ML-CONTEXT.md (ML side and docintel contract). 4. docs/BUILD-PLAN.md (phases). 5. docs/PROGRESS.md (what is done).
