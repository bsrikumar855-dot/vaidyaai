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
- T1.1 group (a) done, uncommitted: docker-compose Postgres 16.16, `.env.example`, `scripts/db_bootstrap.py`, CI
  `integration` job, Makefile targets (`db-up`, `db-down`, `db-bootstrap`, `test-integration`), `integration` marker.
  Closes TODO(T0.1-compose).
- T1.1 group (b) done, uncommitted: Alembic (`alembic.ini`, `alembic/env.py`, hand-written `0001_schema.py`, `make migrate`),
  `app/db/models.py` (15 tables), `app/db/config.py`, `app/db/loaders.py::task_from_row`. `care_tasks` CHECKs mirror the Task
  constructor; every row-to-Task load goes through the validating constructor (AST-scan test forbids `__new__`,
  `__setattr__`, `__dict__`, `setattr`, `vars`, `model_construct` under `app/`). The Task constructor now also rejects values that
  are not members of `TaskType`, `Status` or `CloseReason` (found by the agreement test; the CHECK was not loosened).
  **The table list is an unconfirmed reconstruction (see questions 28-30): the PRD data model was not available.**
- TODO(T1.1c): RLS policies (FORCE, NULLIF on `app.clinic_id`), grants (no DELETE; `audit_log` INSERT and SELECT only),
  two-tenant, fail-closed and pooled-connection tests, "a table without RLS fails a test", and mutations. Nothing in (b)
  enables RLS or grants anything to the app role, so the app role cannot read these tables yet.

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
21. (T1.1 plan) The PRD's 13 table names are not in the repo. T1.1 waits for the PRD data-model section to reconcile the
    table list (names, a possible call-attempt/outcome table, consent purpose names) before any code.
22. (T1.2 design constraint) Do not build login-by-phone or secure-link lookup as `SECURITY DEFINER` functions owned by the
    migration role. Under `FORCE ROW LEVEL SECURITY` with a NOBYPASSRLS owner, the function still runs under RLS, and with
    no `app.clinic_id` set it returns zero rows. T1.2 needs a dedicated lookup role with a narrow policy (for example
    lookup by phone or token hash only, returning only the clinic id and user id), tested as that role.
23. (T1.1) DPDP erasure and consent-withdrawal deletion path: the app role has no DELETE grant, so a defined process and
    role are needed later (who may erase, what is kept for audit, how `audit_log` is treated).
24. (T1.1) `users.phone` uniqueness: global (login lookup before the clinic is known) or per clinic (a person working at two
    clinics). Decide before T1.2.
25. (T1.1a) `users.phone` is globally unique for T1.1 (Shreekumar's default); revisit if one person works at two clinics.
26. (T1.1a) CI's Postgres service uses `POSTGRES_HOST_AUTH_METHOD=trust` so no password is stored in git; role passwords are
    generated per run. Passwords are therefore not exercised in CI (they are locally, where scram is on). `CREATE ROLE ... PASSWORD`
    sends the password in the statement text, so `log_statement=all` would log it: dev and CI only, production roles are
    provisioned by the host.
27. (T1.1a) Port 5432 was already in use on the development machine, so the local `.env` uses `POSTGRES_PORT=55432`.
28. (T1.1b, UNCONFIRMED) The 15 tables are a reconstruction, not the PRD data model: clinics, clinic_settings, users, patients,
    consents, test_orders, care_tasks, documents, report_matches, corrections, message_templates, messages, secure_links,
    audit_log, plus `call_attempts` (the 15th, added at Shreekumar's direction). Names, columns and the enum values below
    must be checked against the PRD: `clinic_settings.docintel_mode` off/shadow/live; user roles doctor/staff/clinic_admin;
    consent channels sms/whatsapp/none and purposes reminders/results_notice/model_improvement; `next_step` values
    no_action/repeat_test/review_visit/refer/call_patient; call outcomes reached/no_answer/wrong_number/call_back_later/declined;
    document types pdf/jpeg/png with a 20 MiB cap; languages en/ta.
29. (T1.1b, UNCONFIRMED) Product-side CHECKs that the Task constructor does not carry: an acknowledged task must record who,
    when and the next step; a closed task must record who and when; an investigation must link an order and a review must
    not; a shadow-mode or training-export clinic must have the signed model-improvement agreement; a confirmed report
    match needs a patient, an order and a confirming user, and a reversal needs a non-blank reason; one confirmed match per
    document; one active consent per patient, channel and purpose. Confirm each is wanted before relying on it.
30. (T1.1b) Postgres CHECK passes when its expression is NULL, so every `care_tasks` CHECK carries explicit `IS NOT NULL`
    guards. A new CHECK must do the same, and the agreement test (constructor versus database over about 2,900 rows) will
    show a gap if it does not.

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

## T1.1a mutation spot-check (`scripts/db_bootstrap.py`; first failing unit test and first failing integration test shown)
13 mutants, 13 killed, 0 survived. Unit tests use a recording fake connection; integration tests run the real script
against Postgres 16.

| Mutation | Killed by |
|---|---|
| role NOBYPASSRLS -> BYPASSRLS | unit: test_db_bootstrap.py::test_roles_can_never_be_superusers_or_bypass_row_security; integration: test_bootstrap.py::test_roles_have_no_dangerous_attributes |
| role NOSUPERUSER -> SUPERUSER | unit: test_db_bootstrap.py::test_roles_can_never_be_superusers_or_bypass_row_security; integration: test_bootstrap.py::test_roles_have_no_dangerous_attributes |
| role NOCREATEROLE -> CREATEROLE | unit: test_db_bootstrap.py::test_roles_can_never_be_superusers_or_bypass_row_security; integration: test_bootstrap.py::test_roles_have_no_dangerous_attributes |
| role NOCREATEDB -> CREATEDB | unit: test_db_bootstrap.py::test_roles_can_never_be_superusers_or_bypass_row_security; integration: test_bootstrap.py::test_roles_have_no_dangerous_attributes |
| role NOREPLICATION -> REPLICATION | unit: test_db_bootstrap.py::test_roles_can_never_be_superusers_or_bypass_row_security; integration: test_bootstrap.py::test_roles_have_no_dangerous_attributes |
| role LOGIN -> NOLOGIN | unit: test_db_bootstrap.py::test_roles_can_never_be_superusers_or_bypass_row_security; integration: test_bootstrap.py::test_roles_have_no_dangerous_attributes |
| database not revoked from PUBLIC | unit: test_db_bootstrap.py::test_fresh_server_creates_roles_database_and_locks_down_the_schema; integration: test_bootstrap.py::test_other_roles_cannot_connect_to_the_database |
| app not granted CONNECT | unit: test_db_bootstrap.py::test_fresh_server_creates_roles_database_and_locks_down_the_schema; integration: test_bootstrap.py::test_migration_role_can_create_tables_and_app_role_cannot |
| database owner is not the migration role | unit: test_db_bootstrap.py::test_fresh_server_creates_roles_database_and_locks_down_the_schema; integration: test_bootstrap.py::test_migration_role_owns_the_database_and_schema |
| schema not owned by migration role | unit: test_db_bootstrap.py::test_fresh_server_creates_roles_database_and_locks_down_the_schema; integration: test_bootstrap.py::test_migration_role_owns_the_database_and_schema |
| schema not revoked from PUBLIC | unit: test_db_bootstrap.py::test_fresh_server_creates_roles_database_and_locks_down_the_schema; integration: test_bootstrap.py::test_migration_role_owns_the_database_and_schema |
| app not granted schema USAGE | unit: test_db_bootstrap.py::test_fresh_server_creates_roles_database_and_locks_down_the_schema; integration: test_bootstrap.py::test_migration_role_can_create_tables_and_app_role_cannot |
| existing roles not refreshed (always CREATE) | unit: test_db_bootstrap.py::test_running_again_alters_existing_roles_and_keeps_the_database; integration: test_bootstrap.py::test_running_twice_keeps_the_same_result |

## T1.1b mutation spot-check (hand-made mutants of `alembic/versions/0001_schema.py`, one at a time, scratch copy; first failing integration test shown)
36 mutants, 36 killed, 0 survived. Two mutants first survived and led to changes: the `close_fields` clause `status_before_close <> 'closed'` was redundant with
`ck_care_tasks_before_close_valid` (removed from the model and migration), and no test accepted `next_step = 'refer'`
(`test_every_allowed_next_step_is_accepted` added). The catalog-parity and `compare_metadata` tests were deselected while mutating, since a
mutated migration is meant to differ from the models.

| Mutation | Killed by |
|---|---|
| acknowledged state: only one direction | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| acknowledged state: uses plain status, not effective status | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| patient_informed no longer needs acknowledged | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| documents: report states need >= 1 -> >= 0 | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| documents: time states need = 0 -> >= 0 | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| close_fields: closed without a close_reason | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| type_fields: due_from <= due_to -> < | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| type_fields: investigation may recur | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| recurrence may be blank | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| before_close_valid: investigation lacks report_received | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| close_reason_valid: entered_in_error not allowed | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| type_status: review cannot be closed | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| type_status: investigation cannot await inform | test_care_task_constraints.py::test_constructor_and_check_constraints_agree_on_every_case |
| care_tasks.patient FK not composite | test_care_task_constraints.py::test_a_task_cannot_reference_another_clinics_rows[change0] |
| care_tasks.owner FK not composite | test_care_task_constraints.py::test_a_task_cannot_reference_another_clinics_rows[change1] |
| care_tasks.order FK not composite | test_care_task_constraints.py::test_a_task_cannot_reference_another_clinics_rows[change2] |
| messages.task FK not composite | test_schema.py::test_foreign_keys_between_tenant_tables_are_composite_on_clinic_id |
| ack_record: next_step not tied to acknowledged | test_care_task_constraints.py::test_database_only_checks_reject_inconsistent_records[ck_care_tasks_ack_record-change3] |
| informed_record: informed_at not tied | test_care_task_constraints.py::test_database_only_checks_reject_inconsistent_records[ck_care_tasks_informed_record-change5] |
| closed_record: closed_by not required | test_care_task_constraints.py::test_closed_and_order_records_must_match_the_task[ck_care_tasks_closed_record-kwargs0-change0] |
| order_link removed | test_care_task_constraints.py::test_database_only_checks_reject_inconsistent_records[ck_care_tasks_order_link-change6] |
| next_step_valid: refer not allowed | test_care_task_constraints.py::test_every_allowed_next_step_is_accepted[refer] |
| users.phone not unique | test_other_constraints.py::test_each_rule_rejects_what_it_should[users:uq_users_phone:7] |
| one active consent per patient/channel/purpose dropped | test_other_constraints.py::test_each_rule_rejects_what_it_should[consents:ux_consents_active:20] |
| one confirmed match per document dropped | test_other_constraints.py::test_each_rule_rejects_what_it_should[report_matches:ux_report_matches_confirmed:38] |
| message idempotency key dropped | test_other_constraints.py::test_each_rule_rejects_what_it_should[messages:uq_messages_idempotency:49] |
| secure link token not unique | test_other_constraints.py::test_each_rule_rejects_what_it_should[secure_links:uq_secure_links_token_hash:53] |
| reversal does not need a reason | test_other_constraints.py::test_each_rule_rejects_what_it_should[report_matches:ck_report_matches_status_fields:35] |
| model_improvement may name a channel | test_other_constraints.py::test_each_rule_rejects_what_it_should[consents:ck_consents_channel_for_purpose:15] |
| shadow without signed agreement allowed | test_other_constraints.py::test_each_rule_rejects_what_it_should[clinic_settings:ck_clinic_settings_agreement_needed:2] |
| document size cap raised | test_other_constraints.py::test_each_rule_rejects_what_it_should[documents:ck_documents_size:27] |
| patient needs no age or dob | test_other_constraints.py::test_each_rule_rejects_what_it_should[patients:ck_patients_age_known:11] |
| order dates unchecked | test_other_constraints.py::test_each_rule_rejects_what_it_should[test_orders:ck_test_orders_dates:23] |
| secure link expiry unchecked | test_other_constraints.py::test_each_rule_rejects_what_it_should[secure_links:ck_secure_links_expiry:51] |
| downgrade forgets a table | test_schema.py::test_upgrade_downgrade_upgrade_works |
| downgrade skipped entirely | test_schema.py::test_upgrade_downgrade_upgrade_works |

### T1.1b mutants of the new Task constructor enum checks (`app/domain/status_engine.py::_check_enums`, unit tests)
6 mutants: 5 killed, 1 equivalent. Two first survived (a plain but valid string such as `"due"` equals the enum member, so later
checks accepted it); `INVALID_TASKS` gained two plain-string cases, which both now fail on the mutants.

| Mutation | Result |
|---|---|
| `type` enum check removed | killed: test_status_engine.py invalid-task cases ("task type is not a TaskType") |
| `status` enum check removed | killed: "status is a plain string, even a valid one" |
| `status_before_close` enum check removed | killed: "status_before_close is a plain string, even a valid one" |
| `close_reason` enum check removed | killed: "close_reason is not a CloseReason" |
| `status_before_close = None` rejected | killed: every open task fails to build |
| `_check_enums` run after `_check_documents_count` | equivalent: both raise `InvalidTaskError`; only which message wins differs |
