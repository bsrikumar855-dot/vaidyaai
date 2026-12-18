# PROGRESS

Task order: T0.1 skeleton + CI + banned terms -> T0.2 status engine -> T1.1 schema + RLS -> T1.2 auth + audit -> T1.3 consent.
One task per commit, task ID first in the message.

## Done
- T0.1 skeleton + CI + banned terms: uv project (Python 3.12), FastAPI `/healthz`, ruff, mypy strict, pytest with
  coverage gate, banned-terms check with a reasoned allow-list, `make check`, GitHub Actions (check + gitleaks).
- T0.1b banned-terms rule 3 gap (uncommitted, for Shreekumar to commit): identifier AST pass over `app/` (names, attributes,
  arguments, keywords, function and class names, import names, exception aliases) with snake_case and camelCase splitting;
  OpenAPI schema scan test; process exit-code tests.
- T0.2 status engine (uncommitted, for Shreekumar to commit): `app/domain/status_engine.py` (frozen dataclasses, `evaluate`,
  `apply`, events, effects, construction invariants) and `app/domain/clock.py` (`today_ist`). Unit tests in `tests/unit/`;
  100% line and branch coverage on both modules. Dependency added: `tzdata` (slim containers have no system tz database,
  so `Asia/Kolkata` lookups would fail). Mutation spot-check: 58 hand-made mutants, all killed (list at the end of this file).

## Deferred / TODO
- TODO(T0.1-web): Next.js web skeleton (`web/`, ESLint, Playwright) deferred from T0.1; banned-terms scope for `web/src`
  and `web/messages` must be settled when it is added (Tailwind classes such as `font-normal` will need reasoned entries).
- TODO(T0.1-compose): docker-compose + local Postgres 16 not in T0.1; needed before T1.1.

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
9. Identifier scan is strict: any identifier containing a listed word as a whole word is a hit, including third-party names
   (for example a class called `NormalDist`). Those need an allow-list entry with a reason. Not yet covered by the AST pass:
   pattern-match capture names, PEP 695 type parameters, `global`/`nonlocal` names.
10. Prose matching also tolerates identifier-style text, so a string like `"is_normal"` is now a hit as well as `"is normal"`.
11. CI first run (push of T0.1 + T0.1b): `check` job green. `gitleaks` job failed only because the first push's range
    started at the parent of the root commit (`d505b19^`, which does not exist); gitleaks reported no leaks. Known first-push
    quirk, no workflow change made. Later pushes use a valid range; confirm the next run is green.
12. (T0.2) Early completion of a review before `due_from`: engine is strict, Close(completed) only from due/overdue. Staff can
    only use the other reasons, none of which fits "patient came early" and entered_in_error would corrupt the on-time metric.
    Raise in the clinic interviews; a likely fix is allowing completed from scheduled once a visit is recorded.
13. (T0.2) A document arriving after acknowledgement: engine raises IllegalTransition (strict). The API must park it as
    "unmatched, needs staff" and flag it. It must never be dropped ("nothing silently lost").
14. (T0.2) Which tasks staff may close (API layer, engine is role-free). Least-privilege default: doctor/admin close any task
    with any reason and are the only ones who reopen; staff close only with `completed`. Open: a death reported to the front
    desk must stop outbound messages immediately, so staff need an immediate stop for that patient's messages even if they
    cannot close the task as deceased.
15. (T0.2) Wrong-patient reversal: any reversal on an acknowledged task returns it to report_received and clears `acknowledged`
    and `patient_informed` (the engine cannot tell which document the doctor relied on); at 0 documents it returns to the
    time-based status. docs/CONTEXT.md section 6 says reversal "clears acknowledgement" with no document-count condition.
    Still open: a follow-up review already created by a `review_visit` next step is not cancelled by the engine (no effect
    for it), and the patient may already have been told. The API/ops flow must handle both.
16. (T0.2) Reopen then complete a recurring review again emits CreateNextRecurrence a second time; the API must dedupe.
17. (T0.2) A second PatientInformed on an already-informed task raises IllegalTransition (strict reading).
18. (T0.2) `next_step` is not a Task field; the API must persist it (for example on the acknowledgement record).
19. (T0.2) `apply()` evaluates the task against `today` before checking legality, so a stale stored status (nightly job not yet
    run) never causes a wrong rejection, and `status_before_close` holds the evaluated status. Confirmed by Shreekumar.
20. (T0.2) The engine never decides dates for recurring or follow-up tasks: `recurrence` is an opaque non-empty string and
    effects carry no dates. The API (or a later task) owns those, with doctor confirmation.

## T0.2 mutation spot-check (hand-made mutants, one at a time, scratch copy; first failing test shown)
Re-run recipe: copy the repo, apply one text change to `app/domain/status_engine.py` or `clock.py`, run
`pytest tests/unit --no-cov -x`. 58 mutants, 58 killed, 0 survived. Four checks that proved redundant with the Task
invariants were removed rather than tested around: the type checks in reversal and acknowledge, the `status` half of the
FR-16 close condition (`patient_informed` is only possible in awaiting_patient_inform), and the `tzinfo is None` clause
in the clock (`utcoffset()` is None whenever tzinfo is). Three more unreachable branches (missing date fields, missing
`status_before_close`, the documents==0 clause in evaluate) were replaced by `cast`, with the guarantee stated in the
docstring and enforced by the constructor tests; the tests that forced invalid fields past validation were deleted.

| Mutation | Killed by |
|---|---|
| review window: today < due_from -> <= | `test_single_day_review_window_is_valid` |
| review window: today <= due_to -> < | `test_single_day_review_window_is_valid` |
| investigation: today > expected_by -> >= | `test_evaluate_investigation_boundaries[today2-scheduled-scheduled]` |
| evaluate: sticky states change | `test_sticky_states_never_change_in_evaluate[investigation-report_received-1]` |
| confirm: allowed from awaiting_patient_inform | `test_transition_matrix[inv-awaiting-inform:confirm]` |
| confirm: increment by 2 | `test_further_documents_increment_without_a_status_change` |
| confirm: review allowed | `test_transition_matrix[review-scheduled:confirm]` |
| reverse: docs left keeps acknowledged | `test_reversal_with_documents_left_returns_to_report_received[inform]` |
| reverse: docs left keeps patient_informed | `test_reversal_with_documents_left_returns_to_report_received[informed]` |
| reverse: docs left status not reset | `test_reversal_with_documents_left_returns_to_report_received[inform]` |
| reverse: remaining > 0 -> > 1 | `test_doctor_can_acknowledge_again_after_a_reversal` |
| reverse at 0: do not set scheduled first (flaw 1) | `test_transition_matrix[inv-report-received:reverse]` |
| reverse at 0: skip evaluate | `test_transition_matrix[inv-report-received:reverse]` |
| reverse at 0: keep acknowledged | `test_transition_matrix[inv-awaiting-inform:reverse]` |
| reverse at 0: keep patient_informed | `test_transition_matrix[inv-informed:reverse]` |
| reverse: not allowed from awaiting_patient_inform | `test_transition_matrix[inv-awaiting-inform:reverse]` |
| ack: effect for wrong next step | `test_acknowledged_effects_only_for_review_visit[review_visit]` |
| ack: effect always | `test_transition_matrix[inv-report-received:ack]` |
| ack: allowed from scheduled | `test_transition_matrix[review-scheduled:ack]` |
| informed: second call allowed | `test_transition_matrix[inv-informed:informed]` |
| close: closed task can close again | `test_transition_matrix[review-closed-from-scheduled:close_transferred]` |
| close: review completed allowed from scheduled | `test_transition_matrix[review-scheduled:close_completed]` |
| close: review completed not allowed from overdue | `test_transition_matrix[review-overdue:close_completed]` |
| close: FR-16 informed check dropped | `test_transition_matrix[inv-awaiting-inform:close_completed]` |
| close: FR-16 always allowed for investigations | `test_transition_matrix[inv-scheduled:close_completed]` |
| reverse: allowed from scheduled/awaiting_report | `test_transition_matrix[review-scheduled:reverse]` |
| reverse: allowed on a review | `test_transition_matrix[review-due:reverse]` |
| ack: allowed from awaiting_patient_inform | `test_transition_matrix[inv-awaiting-inform:ack]` |
| close: status_before_close not stored | `test_transition_matrix[inv-report-received:close_transferred]` |
| close: reason not stored | `test_fr16_close_matrix_for_investigations[scheduled-transferred]` |
| close: recurrence effect for every reason | `test_recurrence_effect_only_for_a_completed_review[transferred]` |
| close: recurrence effect needs no recurrence | `test_transition_matrix[review-due:close_completed]` |
| close: recurrence needs_confirmation False | `test_recurrence_effect_only_for_a_completed_review[completed]` |
| reopen: allowed when not closed | `test_transition_matrix[review-scheduled:reopen]` |
| reopen: skip evaluate | `test_reopen_re_evaluates_for_today[task0-today0-due]` |
| apply: skip evaluate first | `test_today_must_be_a_plain_date[bad_today0]` |
| plain date: datetime accepted | `test_invalid_task_is_rejected[review` |
| task: due_from == due_to rejected | `test_single_day_review_window_is_valid` |
| task: due_from after due_to accepted | `test_invalid_task_is_rejected[review` |
| task: negative documents accepted | `test_invalid_task_is_rejected[negative` |
| task: bool documents accepted | `test_invalid_task_is_rejected[boolean` |
| task: acknowledged consistency dropped | `test_invalid_task_is_rejected[acknowledged` |
| task: patient_informed without ack accepted | `test_invalid_task_is_rejected[patient_informed` |
| task: review with documents accepted | `test_invalid_task_is_rejected[review` |
| task: report_received without document accepted | `test_invalid_task_is_rejected[report_received` |
| task: review with expected_by accepted | `test_invalid_task_is_rejected[review` |
| task: investigation with due_from accepted | `test_invalid_task_is_rejected[investigation` |
| task: investigation recurrence accepted | `test_invalid_task_is_rejected[investigation` |
| task: blank recurrence accepted | `test_invalid_task_is_rejected[review` |
| task: wrong-type status accepted | `test_invalid_task_is_rejected[review` |
| task: closed without reason accepted | `test_invalid_task_is_rejected[closed` |
| task: open with close fields accepted | `test_invalid_task_is_rejected[open` |
| event: Acknowledged accepts any value | `test_next_step_is_required` |
| event: Close accepts any value | `test_close_reason_is_required` |
| evaluate: today type unchecked | `test_today_type_is_checked_even_when_the_status_is_sticky[investigation-report_received0]` |
| clock: converts to UTC instead of IST | `clock: test_today_ist[now0-expected0]` |
| clock: naive accepted (utcoffset clause) | `clock: test_naive_datetime_is_rejected` |
| clock: non-datetime accepted | `clock: test_non_datetime_is_rejected` |
