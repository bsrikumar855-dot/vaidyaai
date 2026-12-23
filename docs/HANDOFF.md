# Handoff

You are taking over two projects. Both are called VaidyaAI, but they are separate codebases and different products.

| | A. Care-loop tracker | B. Lab-report intelligence |
|---|---|---|
| Repo | `bsrikumar855-dot/vaidyaai` (private: ask to be added) | `suchitchopade3110-arch/Vaidyaa-AI` (public) |
| Branch | `main` | `v2/verified-lab-intelligence` (not `main`), open as PR 33 |
| What it does | Reviews and ordered tests become tasks with a due date, an owner and a closing record | Upload a lab report, a clinician confirms the values, then risk headline, patient explanation, QR share |
| State | Database layer done; no application code yet | Much further along; engine accuracy still below target |
| State checked at | `1a7aa8c`, CI green | `c2cf680` (2026-12-19), read only, never run by me |

**Do not copy code between them.** A forbids diagnosis, risk scoring and clinical interpretation; B does some of
that. Both also have their own `app/`, Alembic migrations, and users, patients and audit tables. A's
`docs/ML-CONTEXT.md` says to build A from scratch and treat B's repo as reference only. Changing that is a decision
for Shreekumar and Suchit.

---

## A. Care-loop tracker (this repo)

### Read first, in this order
`AGENTS.md`, `docs/CONTEXT.md`, `docs/DECISIONS.md`, `docs/ML-CONTEXT.md`, `docs/BUILD-PLAN.md`, `docs/PROGRESS.md`.
`DECISIONS.md` wins over `BUILD-PLAN.md`. Some entries in `PROGRESS.md` still say "uncommitted"; they are all
committed and pushed.

### Rules that shape every change
The full list is in `AGENTS.md`. The ones that catch people out:
- Deterministic code decides status and due dates. Only `app/domain/status_engine.py` writes `care_tasks.status`.
- Nothing auto-closes.
- `clinic_id` comes from the token only. Every table has row-level security, and tests use two clinics.
- No "normal", "abnormal", "benign", "diagnosis" or "risk score" in our own strings or names. CI checks this; never
  edit the banned list to pass.
- A requirement is done only when a test would fail without it.

Way of working: plan first, one task per commit with the task ID first, paste real command output.

### Done
- T0.1: skeleton, `/healthz`, ruff, mypy strict, pytest, banned-terms check, CI.
- T0.2: status engine and Asia/Kolkata clock (`app/domain/`).
- T1.1: Postgres 16, role bootstrap, 15 tables, `care_tasks` CHECKs that mirror the `Task` constructor, loader,
  row-level security with least-privilege grants, `app/db/tenant.py::set_clinic`. Mutation lists are at the end of
  `PROGRESS.md`.

### Set up
Needs `uv` and Docker.

```bash
cp .env.example .env
```

Replace every `change-me` in `.env`. If port 5432 is taken, change `POSTGRES_PORT`. Then:

```bash
make db-up && make db-bootstrap && make migrate
```

```bash
make check && make test-integration
```

### Things that will trip you up
- `make check` does not run the integration tests. `make test-integration` and the CI `integration` job do.
- Run `uv run ruff check --no-cache .` before pushing. A stale cache let a failing import order through once.
- Row-level security is forced, so even the migration role sees nothing until a clinic is set
  (`tests/integration/tenancy.py` in tests, `set_clinic` in the app).
- `INSERT ... RETURNING` can hide a missing `WITH CHECK` in an isolation test.
- **The data model is unconfirmed.** The PRD's data-model section was not available, so the 15 tables are a
  reconstruction (`PROGRESS.md` questions 28 and 29). Check it before building on it.
- Do not load real patient data yet: there is no authentication and no audit-on-read.

### Next: T1.2, auth and audit
- Login by phone and secure-link lookup need a dedicated lookup role with a narrow policy, not a `SECURITY DEFINER`
  function (question 22).
- Audit every read and change in the same transaction.
- Settle questions 23 to 25 and 34 first (erasure, phone uniqueness, who changes the compliance switches).
- After that: T1.3 consent, the web app (`TODO(T0.1-web)`), and the docintel client against `contracts/` (not
  created yet). The docintel service is Suchit's repo; it returned 404 from the development machine.
- Shreekumar still needs to make the `check` and `integration` jobs required checks on `main`.

---

## B. Lab-report intelligence

### Before you push anything
PR 33 was opened by `Shruthi-Senthilkumar`. Ask them who is working on the branch.

### Read first, on the v2 branch
`docs/PRD.md`, `docs/PROGRESS.md`, `docs/DECISIONS.md`, `plans/P3.md`, `reviews/P3-zoro.md`. The `AGENTS.md` there
only describes a React app. The PRD is written as instructions to an autonomous coding agent ("never ask the
user"), so decide how you want your own tools to behave before pointing one at it.

### Where it stands
- Phases P0 to P2 are closed. P3 (engine and accuracy) is in progress: T01 to T11 are logged as done out of 24.
- Next is T12 (form blocks and CSV header roles), then T13 (review of T09 to T12).
- Accuracy targets were not met at the last full run recorded, at P2 close. On held-out data, silent errors were
  18.30% (target at most 0.5% native text) and critical recall 71.11% (target 100%). Later P3 numbers on the dev
  split are better; no newer held-out figure is in `PROGRESS.md`. These are the repo's numbers, not rerun by me.

### Set up
Needs Python 3.11, Postgres 16 and Redis 7. On Windows use WSL2. Full commands are in Appendix C of `docs/PRD.md`.

```bash
git clone -b v2/verified-lab-intelligence https://github.com/suchitchopade3110-arch/Vaidyaa-AI.git
```

`scripts/dev_up.sh` starts local services without Docker. It assumes a Linux machine with Postgres and Redis
installed, plus `.venv` and `.env` already in place. `make eval` is the accuracy gate.

### Cautions
- The repo is **public**. Never commit real lab reports, patient details or keys.
- It is not cleared for clinical use (see its `README.md`).
- Work on the branch; its PRD says never to commit to `main`, force-push or merge.

---

## Ask Shreekumar
1. Access to the private repo A.
2. Which project comes first.
3. Whether A and B stay separate (the current documents say they do).
4. The PRD data-model section for A.
