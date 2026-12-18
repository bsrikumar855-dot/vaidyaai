"""Create the care-loop tables, constraints and indexes.

The statements below are the DDL for app/db/models.py, written out in full and frozen here, so
this migration does not change when the models do. Tests compare the migrated catalog with the
models' catalog. Row-level security and grants are added by the next revision.

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = (
    r"""
CREATE TABLE clinics (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	name TEXT NOT NULL,
	is_active BOOLEAN DEFAULT true NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_clinics PRIMARY KEY (id),
	CONSTRAINT ck_clinics_name_not_blank CHECK (btrim(name) <> '')
)
""",
    r"""
CREATE TABLE clinic_settings (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	docintel_mode TEXT DEFAULT 'off' NOT NULL,
	matching_paused BOOLEAN DEFAULT false NOT NULL,
	training_export_enabled BOOLEAN DEFAULT false NOT NULL,
	model_improvement_agreement_signed BOOLEAN DEFAULT false NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_clinic_settings PRIMARY KEY (id),
	CONSTRAINT uq_clinic_settings_clinic UNIQUE (clinic_id),
	CONSTRAINT ck_clinic_settings_mode CHECK (docintel_mode IN ('off', 'shadow', 'live')),
	CONSTRAINT ck_clinic_settings_agreement_needed CHECK ((docintel_mode <> 'shadow' AND NOT training_export_enabled) OR model_improvement_agreement_signed),
	CONSTRAINT fk_clinic_settings_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE TABLE message_templates (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	name TEXT NOT NULL,
	channel TEXT NOT NULL,
	language TEXT NOT NULL,
	body TEXT NOT NULL,
	provider_template_id TEXT,
	is_active BOOLEAN DEFAULT true NOT NULL,
	CONSTRAINT pk_message_templates PRIMARY KEY (id),
	CONSTRAINT uq_message_templates_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT uq_message_templates_variant UNIQUE (clinic_id, name, channel, language),
	CONSTRAINT ck_message_templates_channel CHECK (channel IN ('sms', 'whatsapp')),
	CONSTRAINT ck_message_templates_language CHECK (language IN ('en', 'ta')),
	CONSTRAINT fk_message_templates_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE TABLE patients (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	full_name TEXT NOT NULL,
	sex TEXT NOT NULL,
	dob DATE,
	age_years SMALLINT,
	phone TEXT,
	preferred_language TEXT DEFAULT 'en' NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_patients PRIMARY KEY (id),
	CONSTRAINT uq_patients_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT ck_patients_name_not_blank CHECK (btrim(full_name) <> ''),
	CONSTRAINT ck_patients_sex CHECK (sex IN ('female', 'male', 'other')),
	CONSTRAINT ck_patients_age_range CHECK (age_years IS NULL OR age_years BETWEEN 0 AND 130),
	CONSTRAINT ck_patients_age_known CHECK (dob IS NOT NULL OR age_years IS NOT NULL),
	CONSTRAINT ck_patients_phone_format CHECK (phone IS NULL OR phone ~ '^\+[1-9][0-9]{7,14}$'),
	CONSTRAINT ck_patients_language CHECK (preferred_language IN ('en', 'ta')),
	CONSTRAINT fk_patients_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE TABLE users (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	full_name TEXT NOT NULL,
	role TEXT NOT NULL,
	phone TEXT NOT NULL,
	password_hash TEXT,
	is_active BOOLEAN DEFAULT true NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_users PRIMARY KEY (id),
	CONSTRAINT uq_users_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT uq_users_phone UNIQUE (phone),
	CONSTRAINT ck_users_role CHECK (role IN ('doctor', 'staff', 'clinic_admin')),
	CONSTRAINT ck_users_phone_format CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),
	CONSTRAINT fk_users_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE TABLE audit_log (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	actor_user_id UUID,
	actor_role TEXT,
	action TEXT NOT NULL,
	entity_type TEXT NOT NULL,
	entity_id UUID,
	before_data JSONB,
	after_data JSONB,
	request_id TEXT,
	CONSTRAINT pk_audit_log PRIMARY KEY (id),
	CONSTRAINT uq_audit_log_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_audit_log_actor FOREIGN KEY(clinic_id, actor_user_id) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_audit_log_action CHECK (btrim(action) <> ''),
	CONSTRAINT ck_audit_log_entity_type CHECK (btrim(entity_type) <> ''),
	CONSTRAINT fk_audit_log_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE INDEX ix_audit_log_clinic_at ON audit_log (clinic_id, at)
""",
    r"""
CREATE INDEX ix_audit_log_clinic_entity ON audit_log (clinic_id, entity_type, entity_id)
""",
    r"""
CREATE TABLE consents (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	patient_id UUID NOT NULL,
	channel TEXT NOT NULL,
	purpose TEXT NOT NULL,
	notice_version TEXT NOT NULL,
	given_at TIMESTAMP WITH TIME ZONE NOT NULL,
	recorded_by UUID NOT NULL,
	withdrawn_at TIMESTAMP WITH TIME ZONE,
	withdrawn_by UUID,
	CONSTRAINT pk_consents PRIMARY KEY (id),
	CONSTRAINT uq_consents_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_consents_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_consents_recorded_by FOREIGN KEY(clinic_id, recorded_by) REFERENCES users (clinic_id, id),
	CONSTRAINT fk_consents_withdrawn_by FOREIGN KEY(clinic_id, withdrawn_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_consents_purpose CHECK (purpose IN ('reminders', 'results_notice', 'model_improvement')),
	CONSTRAINT ck_consents_channel_for_purpose CHECK ((purpose = 'model_improvement' AND channel = 'none') OR (purpose <> 'model_improvement' AND channel IN ('sms', 'whatsapp'))),
	CONSTRAINT ck_consents_notice_version CHECK (btrim(notice_version) <> ''),
	CONSTRAINT ck_consents_withdrawal CHECK ((withdrawn_at IS NULL) = (withdrawn_by IS NULL) AND (withdrawn_at IS NULL OR withdrawn_at >= given_at)),
	CONSTRAINT fk_consents_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE UNIQUE INDEX ux_consents_active ON consents (clinic_id, patient_id, channel, purpose) WHERE withdrawn_at IS NULL
""",
    r"""
CREATE TABLE documents (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	uploaded_by UUID NOT NULL,
	storage_key TEXT NOT NULL,
	sha256 TEXT NOT NULL,
	content_type TEXT NOT NULL,
	size_bytes INTEGER NOT NULL,
	intake_state TEXT DEFAULT 'received' NOT NULL,
	shadow BOOLEAN DEFAULT false NOT NULL,
	model_versions JSONB,
	extraction JSONB,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_documents PRIMARY KEY (id),
	CONSTRAINT uq_documents_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_documents_uploaded_by FOREIGN KEY(clinic_id, uploaded_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_documents_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_documents_content_type CHECK (content_type IN ('application/pdf', 'image/jpeg', 'image/png')),
	CONSTRAINT ck_documents_size CHECK (size_bytes BETWEEN 1 AND 20971520),
	CONSTRAINT ck_documents_intake_state CHECK (intake_state IN ('received', 'awaiting_match', 'matched', 'parked')),
	CONSTRAINT fk_documents_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE INDEX ix_documents_clinic_state ON documents (clinic_id, intake_state)
""",
    r"""
CREATE TABLE test_orders (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	patient_id UUID NOT NULL,
	ordered_by UUID NOT NULL,
	tests JSONB NOT NULL,
	ordered_on DATE NOT NULL,
	expected_by DATE NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_test_orders PRIMARY KEY (id),
	CONSTRAINT uq_test_orders_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_test_orders_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_test_orders_ordered_by FOREIGN KEY(clinic_id, ordered_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_test_orders_tests_listed CHECK (jsonb_typeof(tests) = 'array' AND jsonb_array_length(tests) >= 1),
	CONSTRAINT ck_test_orders_dates CHECK (expected_by >= ordered_on),
	CONSTRAINT fk_test_orders_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE TABLE care_tasks (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	patient_id UUID NOT NULL,
	owner_user_id UUID NOT NULL,
	order_id UUID,
	source_task_id UUID,
	type TEXT NOT NULL,
	status TEXT NOT NULL,
	due_from DATE,
	due_to DATE,
	expected_by DATE,
	confirmed_documents INTEGER DEFAULT 0 NOT NULL,
	acknowledged BOOLEAN DEFAULT false NOT NULL,
	patient_informed BOOLEAN DEFAULT false NOT NULL,
	recurrence TEXT,
	pending_confirmation BOOLEAN DEFAULT false NOT NULL,
	status_before_close TEXT,
	close_reason TEXT,
	close_note TEXT,
	next_step TEXT,
	acknowledged_by UUID,
	acknowledged_at TIMESTAMP WITH TIME ZONE,
	informed_by UUID,
	informed_at TIMESTAMP WITH TIME ZONE,
	closed_by UUID,
	closed_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_care_tasks PRIMARY KEY (id),
	CONSTRAINT uq_care_tasks_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_care_tasks_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_care_tasks_owner FOREIGN KEY(clinic_id, owner_user_id) REFERENCES users (clinic_id, id),
	CONSTRAINT fk_care_tasks_order FOREIGN KEY(clinic_id, order_id) REFERENCES test_orders (clinic_id, id),
	CONSTRAINT fk_care_tasks_source_task FOREIGN KEY(clinic_id, source_task_id) REFERENCES care_tasks (clinic_id, id),
	CONSTRAINT fk_care_tasks_acknowledged_by FOREIGN KEY(clinic_id, acknowledged_by) REFERENCES users (clinic_id, id),
	CONSTRAINT fk_care_tasks_informed_by FOREIGN KEY(clinic_id, informed_by) REFERENCES users (clinic_id, id),
	CONSTRAINT fk_care_tasks_closed_by FOREIGN KEY(clinic_id, closed_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_care_tasks_type_status CHECK ((type = 'review' AND status IN ('scheduled', 'due', 'overdue', 'closed')) OR (type = 'investigation' AND status IN ('scheduled', 'awaiting_report', 'report_received', 'awaiting_patient_inform', 'closed'))),
	CONSTRAINT ck_care_tasks_type_fields CHECK ((type = 'review' AND due_from IS NOT NULL AND due_to IS NOT NULL AND expected_by IS NULL AND due_from <= due_to) OR (type = 'investigation' AND expected_by IS NOT NULL AND due_from IS NULL AND due_to IS NULL AND recurrence IS NULL)),
	CONSTRAINT ck_care_tasks_recurrence_not_blank CHECK (recurrence IS NULL OR recurrence ~ '[^[:space:]]'),
	CONSTRAINT ck_care_tasks_close_fields CHECK ((status = 'closed' AND close_reason IS NOT NULL AND status_before_close IS NOT NULL) OR (status <> 'closed' AND close_reason IS NULL AND status_before_close IS NULL)),
	CONSTRAINT ck_care_tasks_before_close_valid CHECK (status_before_close IS NULL OR (type = 'review' AND status_before_close IN ('scheduled', 'due', 'overdue')) OR (type = 'investigation' AND status_before_close IN ('scheduled', 'awaiting_report', 'report_received', 'awaiting_patient_inform'))),
	CONSTRAINT ck_care_tasks_close_reason_valid CHECK (close_reason IS NULL OR close_reason IN ('completed', 'transferred', 'declined', 'deceased', 'entered_in_error')),
	CONSTRAINT ck_care_tasks_documents_by_status CHECK (((CASE WHEN status = 'closed' THEN status_before_close ELSE status END) IN ('scheduled', 'due', 'overdue', 'awaiting_report') AND confirmed_documents = 0) OR ((CASE WHEN status = 'closed' THEN status_before_close ELSE status END) IN ('report_received', 'awaiting_patient_inform') AND confirmed_documents >= 1)),
	CONSTRAINT ck_care_tasks_acknowledged_state CHECK (acknowledged = ((CASE WHEN status = 'closed' THEN status_before_close ELSE status END) = 'awaiting_patient_inform')),
	CONSTRAINT ck_care_tasks_informed_needs_ack CHECK (NOT patient_informed OR acknowledged),
	CONSTRAINT ck_care_tasks_next_step_valid CHECK (next_step IS NULL OR next_step IN ('no_action', 'repeat_test', 'review_visit', 'refer', 'call_patient')),
	CONSTRAINT ck_care_tasks_ack_record CHECK (acknowledged = (acknowledged_by IS NOT NULL) AND acknowledged = (acknowledged_at IS NOT NULL) AND acknowledged = (next_step IS NOT NULL)),
	CONSTRAINT ck_care_tasks_informed_record CHECK (patient_informed = (informed_by IS NOT NULL) AND patient_informed = (informed_at IS NOT NULL)),
	CONSTRAINT ck_care_tasks_closed_record CHECK ((status = 'closed') = (closed_by IS NOT NULL) AND (status = 'closed') = (closed_at IS NOT NULL)),
	CONSTRAINT ck_care_tasks_order_link CHECK ((type = 'investigation') = (order_id IS NOT NULL)),
	CONSTRAINT fk_care_tasks_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE INDEX ix_care_tasks_clinic_patient ON care_tasks (clinic_id, patient_id)
""",
    r"""
CREATE INDEX ix_care_tasks_clinic_status ON care_tasks (clinic_id, status)
""",
    r"""
CREATE TABLE corrections (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	document_id UUID NOT NULL,
	field_path TEXT NOT NULL,
	ocr_value TEXT,
	staff_value TEXT NOT NULL,
	edited_by UUID NOT NULL,
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_corrections PRIMARY KEY (id),
	CONSTRAINT uq_corrections_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_corrections_document FOREIGN KEY(clinic_id, document_id) REFERENCES documents (clinic_id, id),
	CONSTRAINT fk_corrections_edited_by FOREIGN KEY(clinic_id, edited_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_corrections_field_path CHECK (btrim(field_path) <> ''),
	CONSTRAINT fk_corrections_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE TABLE report_matches (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	document_id UUID NOT NULL,
	patient_id UUID,
	order_id UUID,
	source TEXT NOT NULL,
	candidates JSONB NOT NULL,
	confidence NUMERIC(5, 4),
	model_version TEXT,
	status TEXT NOT NULL,
	confirmed_by UUID,
	confirmed_at TIMESTAMP WITH TIME ZONE,
	reversed_by UUID,
	reversed_at TIMESTAMP WITH TIME ZONE,
	reversal_reason TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_report_matches PRIMARY KEY (id),
	CONSTRAINT uq_report_matches_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_report_matches_document FOREIGN KEY(clinic_id, document_id) REFERENCES documents (clinic_id, id),
	CONSTRAINT fk_report_matches_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_report_matches_order FOREIGN KEY(clinic_id, order_id) REFERENCES test_orders (clinic_id, id),
	CONSTRAINT fk_report_matches_confirmed_by FOREIGN KEY(clinic_id, confirmed_by) REFERENCES users (clinic_id, id),
	CONSTRAINT fk_report_matches_reversed_by FOREIGN KEY(clinic_id, reversed_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_report_matches_source CHECK (source IN ('model', 'rules', 'manual')),
	CONSTRAINT ck_report_matches_candidates CHECK (jsonb_typeof(candidates) = 'array'),
	CONSTRAINT ck_report_matches_confidence CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
	CONSTRAINT ck_report_matches_status_fields CHECK ((status IN ('suggested', 'rejected') AND confirmed_by IS NULL AND confirmed_at IS NULL AND reversed_by IS NULL AND reversed_at IS NULL AND reversal_reason IS NULL) OR (status = 'confirmed' AND patient_id IS NOT NULL AND order_id IS NOT NULL AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL AND reversed_by IS NULL AND reversed_at IS NULL AND reversal_reason IS NULL) OR (status = 'reversed' AND patient_id IS NOT NULL AND order_id IS NOT NULL AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL AND reversed_by IS NOT NULL AND reversed_at IS NOT NULL AND reversal_reason IS NOT NULL AND btrim(reversal_reason) <> '')),
	CONSTRAINT fk_report_matches_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE UNIQUE INDEX ux_report_matches_confirmed ON report_matches (clinic_id, document_id) WHERE status = 'confirmed'
""",
    r"""
CREATE TABLE call_attempts (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	task_id UUID NOT NULL,
	patient_id UUID NOT NULL,
	called_by UUID NOT NULL,
	attempted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	outcome TEXT NOT NULL,
	note TEXT,
	CONSTRAINT pk_call_attempts PRIMARY KEY (id),
	CONSTRAINT uq_call_attempts_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_call_attempts_task FOREIGN KEY(clinic_id, task_id) REFERENCES care_tasks (clinic_id, id),
	CONSTRAINT fk_call_attempts_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_call_attempts_called_by FOREIGN KEY(clinic_id, called_by) REFERENCES users (clinic_id, id),
	CONSTRAINT ck_call_attempts_outcome CHECK (outcome IN ('reached', 'no_answer', 'wrong_number', 'call_back_later', 'declined')),
	CONSTRAINT fk_call_attempts_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE INDEX ix_call_attempts_clinic_task ON call_attempts (clinic_id, task_id)
""",
    r"""
CREATE TABLE messages (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	patient_id UUID NOT NULL,
	task_id UUID NOT NULL,
	template_id UUID NOT NULL,
	channel TEXT NOT NULL,
	purpose TEXT NOT NULL,
	due_window DATE NOT NULL,
	body TEXT NOT NULL,
	status TEXT DEFAULT 'queued' NOT NULL,
	attempts INTEGER DEFAULT 0 NOT NULL,
	send_after TIMESTAMP WITH TIME ZONE NOT NULL,
	sent_at TIMESTAMP WITH TIME ZONE,
	provider_message_id TEXT,
	last_error TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_messages PRIMARY KEY (id),
	CONSTRAINT uq_messages_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_messages_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_messages_task FOREIGN KEY(clinic_id, task_id) REFERENCES care_tasks (clinic_id, id),
	CONSTRAINT fk_messages_template FOREIGN KEY(clinic_id, template_id) REFERENCES message_templates (clinic_id, id),
	CONSTRAINT uq_messages_idempotency UNIQUE (clinic_id, task_id, template_id, due_window),
	CONSTRAINT ck_messages_channel CHECK (channel IN ('sms', 'whatsapp')),
	CONSTRAINT ck_messages_purpose CHECK (purpose IN ('reminders', 'results_notice')),
	CONSTRAINT ck_messages_status CHECK (status IN ('queued', 'sending', 'sent', 'failed', 'cancelled')),
	CONSTRAINT ck_messages_attempts CHECK (attempts >= 0),
	CONSTRAINT ck_messages_sent_at CHECK ((status = 'sent') = (sent_at IS NOT NULL)),
	CONSTRAINT fk_messages_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
    r"""
CREATE INDEX ix_messages_clinic_status_send_after ON messages (clinic_id, status, send_after)
""",
    r"""
CREATE TABLE secure_links (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	clinic_id UUID NOT NULL,
	patient_id UUID NOT NULL,
	task_id UUID,
	created_by UUID NOT NULL,
	token_hash TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	opened_count INTEGER DEFAULT 0 NOT NULL,
	last_opened_at TIMESTAMP WITH TIME ZONE,
	revoked_at TIMESTAMP WITH TIME ZONE,
	CONSTRAINT pk_secure_links PRIMARY KEY (id),
	CONSTRAINT uq_secure_links_clinic_id_id UNIQUE (clinic_id, id),
	CONSTRAINT fk_secure_links_patient FOREIGN KEY(clinic_id, patient_id) REFERENCES patients (clinic_id, id),
	CONSTRAINT fk_secure_links_task FOREIGN KEY(clinic_id, task_id) REFERENCES care_tasks (clinic_id, id),
	CONSTRAINT fk_secure_links_created_by FOREIGN KEY(clinic_id, created_by) REFERENCES users (clinic_id, id),
	CONSTRAINT uq_secure_links_token_hash UNIQUE (token_hash),
	CONSTRAINT ck_secure_links_token_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_secure_links_expiry CHECK (expires_at > created_at),
	CONSTRAINT ck_secure_links_opened_count CHECK (opened_count >= 0),
	CONSTRAINT fk_secure_links_clinic FOREIGN KEY(clinic_id) REFERENCES clinics (id)
)
""",
)

TABLES_IN_CREATION_ORDER = (
    "clinics",
    "clinic_settings",
    "message_templates",
    "patients",
    "users",
    "audit_log",
    "consents",
    "documents",
    "test_orders",
    "care_tasks",
    "corrections",
    "report_matches",
    "call_attempts",
    "messages",
    "secure_links",
)


def upgrade() -> None:
    connection = op.get_bind()
    for statement in STATEMENTS:
        connection.exec_driver_sql(statement)


def downgrade() -> None:
    connection = op.get_bind()
    for table in reversed(TABLES_IN_CREATION_ORDER):
        connection.exec_driver_sql(f"DROP TABLE {table}")
