# PROGRESS

Task order: T0.1 skeleton + CI + banned terms -> T0.2 status engine -> T1.1 schema + RLS -> T1.2 auth + audit -> T1.3 consent.
One task per commit, task ID first in the message.

## Done
- T0.1 skeleton + CI + banned terms: uv project (Python 3.12), FastAPI `/healthz`, ruff, mypy strict, pytest with
  coverage gate, banned-terms check with a reasoned allow-list, `make check`, GitHub Actions (check + gitleaks).

## Deferred / TODO
- TODO(T0.1-web): Next.js web skeleton (`web/`, ESLint, Playwright) deferred from T0.1; banned-terms scope for `web/src`
  and `web/messages` must be settled when it is added (Tailwind classes such as `font-normal` will need reasoned entries).
- TODO(T0.1-compose): docker-compose + local Postgres 16 not in T0.1; needed before T1.1.
- TODO(T0.1-ci): CI has never run on GitHub (repo not pushed yet); first run may need fixes.

## Open questions
1. `docs/DECISIONS.md` supersedes `docs/BUILD-PLAN.md` wherever they differ (14 tables, `/v1/*` contract with
   `file_url` + `sha256` + `mode`, matching in both places, Suchit's stub). Resolved by Shreekumar; note added at the top of BUILD-PLAN.
2. `AGENTS.md` said `make lint test`; Shreekumar's rule is `make check` (ruff check + format --check, mypy, pytest
   with coverage, banned terms). Resolved: the AGENTS.md workflow line was updated, nothing else in it.
3. Context said a T0.1 already exists at `/home/claude/vaidyaai`; that path is not on this machine. Resolved: T0.1 built fresh.
4. Suchit's `Medical-Intelligence` repo returned 404 from this machine (private, or no access), so its CI and
   forbidden-terms script could not be read. The shape here follows `AGENTS.md` and `docs/BUILD-PLAN.md` instead
   (word list is the 7 words in `AGENTS.md`, word-boundary, case-insensitive, allow-list needs path + term + written reason).
   Open: share read access or the two files so the scripts can be compared and aligned.
5. Layout: `AGENTS.md` uses `app/` at the repo root; `docs/BUILD-PLAN.md` uses `apps/api/`. Followed `AGENTS.md`.
6. Banned-terms scope (strict reading): all Python string constants under `app/` (docstrings included, since OpenAPI
   publishes them) plus text files under `app/templates`, `contracts` and `web/messages`. Comments and identifiers are not scanned.
   Recorded lab responses in `contracts/` that hold lab-printed text will need allow-list entries with reasons.
7. Coverage gate is 90% over `app` and `scripts` (AGENTS.md/NFR-19 name 90% for status rules and access checks; applied globally for now).
8. Starlette 1.10's `TestClient` now wants `httpx2` (the `httpx` path is deprecated), so the dev dependency is `httpx2`.
