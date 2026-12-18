"""Table definitions. Every table has a clinic_id (clinics has id); child rows reference parents
by (clinic_id, id), so a row can never point at another clinic's data.

Every constraint and index is named explicitly. The Alembic migration holds the same DDL, and an
integration test compares the two catalogs. Row-level security and grants come in a later task.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

PHONE_PATTERN = r"^\+[1-9][0-9]{7,14}$"
SHA256_PATTERN = "^[0-9a-f]{64}$"
ROLES = "('doctor', 'staff', 'clinic_admin')"
CHANNELS = "('sms', 'whatsapp')"
REVIEW_STATUSES = "('scheduled', 'due', 'overdue')"
INVESTIGATION_STATUSES = (
    "('scheduled', 'awaiting_report', 'report_received', 'awaiting_patient_inform')"
)
# The state a closed task returns to on reopen; for an open task, its own status.
EFFECTIVE_STATUS = "(CASE WHEN status = 'closed' THEN status_before_close ELSE status END)"


class Base(DeclarativeBase):
    pass


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, server_default=text("gen_random_uuid()"), nullable=False)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


def _pk(table: str) -> PrimaryKeyConstraint:
    return PrimaryKeyConstraint("id", name=f"pk_{table}")


def _scoped_unique(table: str) -> UniqueConstraint:
    """Lets child tables reference (clinic_id, id)."""
    return UniqueConstraint("clinic_id", "id", name=f"uq_{table}_clinic_id_id")


def _fk(table: str, column: str, parent: str, name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["clinic_id", column],
        [f"{parent}.clinic_id", f"{parent}.id"],
        name=f"fk_{table}_{name}",
    )


def _clinic_fk(table: str) -> ForeignKey:
    return ForeignKey("clinics.id", name=f"fk_{table}_clinic")


class Clinic(Base):
    __tablename__ = "clinics"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), nullable=False)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("clinics"),
        CheckConstraint("btrim(name) <> ''", name="ck_clinics_name_not_blank"),
    )


class ClinicSettings(Base):
    __tablename__ = "clinic_settings"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("clinic_settings"), nullable=False)
    docintel_mode: Mapped[str] = mapped_column(Text, server_default=text("'off'"), nullable=False)
    matching_paused: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    training_export_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    model_improvement_agreement_signed: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    __table_args__ = (
        _pk("clinic_settings"),
        UniqueConstraint("clinic_id", name="uq_clinic_settings_clinic"),
        CheckConstraint(
            "docintel_mode IN ('off', 'shadow', 'live')", name="ck_clinic_settings_mode"
        ),
        # Shadow evaluation and training export both need the signed model-improvement agreement.
        CheckConstraint(
            "(docintel_mode <> 'shadow' AND NOT training_export_enabled)"
            " OR model_improvement_agreement_signed",
            name="ck_clinic_settings_agreement_needed",
        ),
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("users"), nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), nullable=False)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("users"),
        _scoped_unique("users"),
        UniqueConstraint("phone", name="uq_users_phone"),
        CheckConstraint(f"role IN {ROLES}", name="ck_users_role"),
        CheckConstraint(f"phone ~ '{PHONE_PATTERN}'", name="ck_users_phone_format"),
    )


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("patients"), nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    sex: Mapped[str] = mapped_column(Text, nullable=False)
    dob: Mapped[date | None] = mapped_column(Date)
    age_years: Mapped[int | None] = mapped_column(SmallInteger)
    phone: Mapped[str | None] = mapped_column(Text)
    preferred_language: Mapped[str] = mapped_column(
        Text, server_default=text("'en'"), nullable=False
    )
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("patients"),
        _scoped_unique("patients"),
        CheckConstraint("btrim(full_name) <> ''", name="ck_patients_name_not_blank"),
        CheckConstraint("sex IN ('female', 'male', 'other')", name="ck_patients_sex"),
        CheckConstraint(
            "age_years IS NULL OR age_years BETWEEN 0 AND 130", name="ck_patients_age_range"
        ),
        CheckConstraint("dob IS NOT NULL OR age_years IS NOT NULL", name="ck_patients_age_known"),
        CheckConstraint(
            f"phone IS NULL OR phone ~ '{PHONE_PATTERN}'", name="ck_patients_phone_format"
        ),
        CheckConstraint("preferred_language IN ('en', 'ta')", name="ck_patients_language"),
    )


class Consent(Base):
    """One row per grant. Active while withdrawn_at is null."""

    __tablename__ = "consents"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("consents"), nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    notice_version: Mapped[str] = mapped_column(Text, nullable=False)
    given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    __table_args__ = (
        _pk("consents"),
        _scoped_unique("consents"),
        _fk("consents", "patient_id", "patients", "patient"),
        _fk("consents", "recorded_by", "users", "recorded_by"),
        _fk("consents", "withdrawn_by", "users", "withdrawn_by"),
        CheckConstraint(
            "purpose IN ('reminders', 'results_notice', 'model_improvement')",
            name="ck_consents_purpose",
        ),
        # model_improvement is not tied to a message channel; the other purposes always are.
        CheckConstraint(
            f"(purpose = 'model_improvement' AND channel = 'none')"
            f" OR (purpose <> 'model_improvement' AND channel IN {CHANNELS})",
            name="ck_consents_channel_for_purpose",
        ),
        CheckConstraint("btrim(notice_version) <> ''", name="ck_consents_notice_version"),
        CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)"
            " AND (withdrawn_at IS NULL OR withdrawn_at >= given_at)",
            name="ck_consents_withdrawal",
        ),
        Index(
            "ux_consents_active",
            "clinic_id",
            "patient_id",
            "channel",
            "purpose",
            unique=True,
            postgresql_where=text("withdrawn_at IS NULL"),
        ),
    )


class TestOrder(Base):
    __tablename__ = "test_orders"
    __test__ = False  # not a pytest class
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("test_orders"), nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    ordered_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    tests: Mapped[Any] = mapped_column(JSONB, nullable=False)
    ordered_on: Mapped[date] = mapped_column(Date, nullable=False)
    expected_by: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("test_orders"),
        _scoped_unique("test_orders"),
        _fk("test_orders", "patient_id", "patients", "patient"),
        _fk("test_orders", "ordered_by", "users", "ordered_by"),
        CheckConstraint(
            "jsonb_typeof(tests) = 'array' AND jsonb_array_length(tests) >= 1",
            name="ck_test_orders_tests_listed",
        ),
        CheckConstraint("expected_by >= ordered_on", name="ck_test_orders_dates"),
    )


class CareTask(Base):
    """A review or an investigation. The CHECKs mirror the Task constructor in the status engine."""

    __tablename__ = "care_tasks"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("care_tasks"), nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    due_from: Mapped[date | None] = mapped_column(Date)
    due_to: Mapped[date | None] = mapped_column(Date)
    expected_by: Mapped[date | None] = mapped_column(Date)
    confirmed_documents: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    acknowledged: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    patient_informed: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    recurrence: Mapped[str | None] = mapped_column(Text)
    pending_confirmation: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    status_before_close: Mapped[str | None] = mapped_column(Text)
    close_reason: Mapped[str | None] = mapped_column(Text)
    close_note: Mapped[str | None] = mapped_column(Text)
    next_step: Mapped[str | None] = mapped_column(Text)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    informed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    informed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    __table_args__ = (
        _pk("care_tasks"),
        _scoped_unique("care_tasks"),
        _fk("care_tasks", "patient_id", "patients", "patient"),
        _fk("care_tasks", "owner_user_id", "users", "owner"),
        _fk("care_tasks", "order_id", "test_orders", "order"),
        _fk("care_tasks", "source_task_id", "care_tasks", "source_task"),
        _fk("care_tasks", "acknowledged_by", "users", "acknowledged_by"),
        _fk("care_tasks", "informed_by", "users", "informed_by"),
        _fk("care_tasks", "closed_by", "users", "closed_by"),
        # --- mirrors of the Task constructor ---
        CheckConstraint(
            "(type = 'review' AND status IN ('scheduled', 'due', 'overdue', 'closed'))"
            " OR (type = 'investigation' AND status IN ('scheduled', 'awaiting_report',"
            " 'report_received', 'awaiting_patient_inform', 'closed'))",
            name="ck_care_tasks_type_status",
        ),
        CheckConstraint(
            "(type = 'review' AND due_from IS NOT NULL AND due_to IS NOT NULL"
            " AND expected_by IS NULL AND due_from <= due_to)"
            " OR (type = 'investigation' AND expected_by IS NOT NULL AND due_from IS NULL"
            " AND due_to IS NULL AND recurrence IS NULL)",
            name="ck_care_tasks_type_fields",
        ),
        CheckConstraint(
            "recurrence IS NULL OR recurrence ~ '[^[:space:]]'",
            name="ck_care_tasks_recurrence_not_blank",
        ),
        CheckConstraint(
            "(status = 'closed' AND close_reason IS NOT NULL AND status_before_close IS NOT NULL)"
            " OR (status <> 'closed' AND close_reason IS NULL AND status_before_close IS NULL)",
            name="ck_care_tasks_close_fields",
        ),
        CheckConstraint(
            f"status_before_close IS NULL"
            f" OR (type = 'review' AND status_before_close IN {REVIEW_STATUSES})"
            f" OR (type = 'investigation' AND status_before_close IN {INVESTIGATION_STATUSES})",
            name="ck_care_tasks_before_close_valid",
        ),
        CheckConstraint(
            "close_reason IS NULL OR close_reason IN"
            " ('completed', 'transferred', 'declined', 'deceased', 'entered_in_error')",
            name="ck_care_tasks_close_reason_valid",
        ),
        CheckConstraint(
            f"({EFFECTIVE_STATUS} IN ('scheduled', 'due', 'overdue', 'awaiting_report')"
            f" AND confirmed_documents = 0)"
            f" OR ({EFFECTIVE_STATUS} IN ('report_received', 'awaiting_patient_inform')"
            f" AND confirmed_documents >= 1)",
            name="ck_care_tasks_documents_by_status",
        ),
        CheckConstraint(
            f"acknowledged = ({EFFECTIVE_STATUS} = 'awaiting_patient_inform')",
            name="ck_care_tasks_acknowledged_state",
        ),
        CheckConstraint(
            "NOT patient_informed OR acknowledged", name="ck_care_tasks_informed_needs_ack"
        ),
        # --- records the product keeps beyond the Task ---
        CheckConstraint(
            "next_step IS NULL OR next_step IN"
            " ('no_action', 'repeat_test', 'review_visit', 'refer', 'call_patient')",
            name="ck_care_tasks_next_step_valid",
        ),
        CheckConstraint(
            "acknowledged = (acknowledged_by IS NOT NULL)"
            " AND acknowledged = (acknowledged_at IS NOT NULL)"
            " AND acknowledged = (next_step IS NOT NULL)",
            name="ck_care_tasks_ack_record",
        ),
        CheckConstraint(
            "patient_informed = (informed_by IS NOT NULL)"
            " AND patient_informed = (informed_at IS NOT NULL)",
            name="ck_care_tasks_informed_record",
        ),
        CheckConstraint(
            "(status = 'closed') = (closed_by IS NOT NULL)"
            " AND (status = 'closed') = (closed_at IS NOT NULL)",
            name="ck_care_tasks_closed_record",
        ),
        CheckConstraint(
            "(type = 'investigation') = (order_id IS NOT NULL)", name="ck_care_tasks_order_link"
        ),
        Index("ix_care_tasks_clinic_status", "clinic_id", "status"),
        Index("ix_care_tasks_clinic_patient", "clinic_id", "patient_id"),
    )


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("documents"), nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    intake_state: Mapped[str] = mapped_column(
        Text, server_default=text("'received'"), nullable=False
    )
    shadow: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)
    model_versions: Mapped[Any | None] = mapped_column(JSONB)
    extraction: Mapped[Any | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("documents"),
        _scoped_unique("documents"),
        _fk("documents", "uploaded_by", "users", "uploaded_by"),
        CheckConstraint(f"sha256 ~ '{SHA256_PATTERN}'", name="ck_documents_sha256"),
        CheckConstraint(
            "content_type IN ('application/pdf', 'image/jpeg', 'image/png')",
            name="ck_documents_content_type",
        ),
        CheckConstraint("size_bytes BETWEEN 1 AND 20971520", name="ck_documents_size"),
        CheckConstraint(
            "intake_state IN ('received', 'awaiting_match', 'matched', 'parked')",
            name="ck_documents_intake_state",
        ),
        Index("ix_documents_clinic_state", "clinic_id", "intake_state"),
    )


class ReportMatch(Base):
    """Every match suggestion and its outcome; a reversal keeps the row and records why."""

    __tablename__ = "report_matches"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("report_matches"), nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    patient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    candidates: Mapped[Any] = mapped_column(JSONB, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    model_version: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversal_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("report_matches"),
        _scoped_unique("report_matches"),
        _fk("report_matches", "document_id", "documents", "document"),
        _fk("report_matches", "patient_id", "patients", "patient"),
        _fk("report_matches", "order_id", "test_orders", "order"),
        _fk("report_matches", "confirmed_by", "users", "confirmed_by"),
        _fk("report_matches", "reversed_by", "users", "reversed_by"),
        CheckConstraint("source IN ('model', 'rules', 'manual')", name="ck_report_matches_source"),
        CheckConstraint("jsonb_typeof(candidates) = 'array'", name="ck_report_matches_candidates"),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1", name="ck_report_matches_confidence"
        ),
        # A link exists only with a staff member's confirmation; a reversal needs a reason.
        CheckConstraint(
            "(status IN ('suggested', 'rejected') AND confirmed_by IS NULL"
            " AND confirmed_at IS NULL AND reversed_by IS NULL AND reversed_at IS NULL"
            " AND reversal_reason IS NULL)"
            " OR (status = 'confirmed' AND patient_id IS NOT NULL AND order_id IS NOT NULL"
            " AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL AND reversed_by IS NULL"
            " AND reversed_at IS NULL AND reversal_reason IS NULL)"
            " OR (status = 'reversed' AND patient_id IS NOT NULL AND order_id IS NOT NULL"
            " AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL AND reversed_by IS NOT NULL"
            " AND reversed_at IS NOT NULL AND reversal_reason IS NOT NULL"
            " AND btrim(reversal_reason) <> '')",
            name="ck_report_matches_status_fields",
        ),
        Index(
            "ux_report_matches_confirmed",
            "clinic_id",
            "document_id",
            unique=True,
            postgresql_where=text("status = 'confirmed'"),
        ),
    )


class Correction(Base):
    __tablename__ = "corrections"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("corrections"), nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    field_path: Mapped[str] = mapped_column(Text, nullable=False)
    ocr_value: Mapped[str | None] = mapped_column(Text)
    staff_value: Mapped[str] = mapped_column(Text, nullable=False)
    edited_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    __table_args__ = (
        _pk("corrections"),
        _scoped_unique("corrections"),
        _fk("corrections", "document_id", "documents", "document"),
        _fk("corrections", "edited_by", "users", "edited_by"),
        CheckConstraint("btrim(field_path) <> ''", name="ck_corrections_field_path"),
    )


class MessageTemplate(Base):
    __tablename__ = "message_templates"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("message_templates"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    provider_template_id: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), nullable=False)
    __table_args__ = (
        _pk("message_templates"),
        _scoped_unique("message_templates"),
        UniqueConstraint(
            "clinic_id", "name", "channel", "language", name="uq_message_templates_variant"
        ),
        CheckConstraint(f"channel IN {CHANNELS}", name="ck_message_templates_channel"),
        CheckConstraint("language IN ('en', 'ta')", name="ck_message_templates_language"),
    )


class Message(Base):
    """Outbox row. The sender checks consent again at send time."""

    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("messages"), nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    template_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    due_window: Mapped[date] = mapped_column(Date, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, server_default=text("'queued'"), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    send_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        _pk("messages"),
        _scoped_unique("messages"),
        _fk("messages", "patient_id", "patients", "patient"),
        _fk("messages", "task_id", "care_tasks", "task"),
        _fk("messages", "template_id", "message_templates", "template"),
        UniqueConstraint(
            "clinic_id", "task_id", "template_id", "due_window", name="uq_messages_idempotency"
        ),
        CheckConstraint(f"channel IN {CHANNELS}", name="ck_messages_channel"),
        CheckConstraint("purpose IN ('reminders', 'results_notice')", name="ck_messages_purpose"),
        CheckConstraint(
            "status IN ('queued', 'sending', 'sent', 'failed', 'cancelled')",
            name="ck_messages_status",
        ),
        CheckConstraint("attempts >= 0", name="ck_messages_attempts"),
        CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="ck_messages_sent_at"),
        Index("ix_messages_clinic_status_send_after", "clinic_id", "status", "send_after"),
    )


class SecureLink(Base):
    __tablename__ = "secure_links"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("secure_links"), nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    opened_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        _pk("secure_links"),
        _scoped_unique("secure_links"),
        _fk("secure_links", "patient_id", "patients", "patient"),
        _fk("secure_links", "task_id", "care_tasks", "task"),
        _fk("secure_links", "created_by", "users", "created_by"),
        UniqueConstraint("token_hash", name="uq_secure_links_token_hash"),
        CheckConstraint(f"token_hash ~ '{SHA256_PATTERN}'", name="ck_secure_links_token_hash"),
        CheckConstraint("expires_at > created_at", name="ck_secure_links_expiry"),
        CheckConstraint("opened_count >= 0", name="ck_secure_links_opened_count"),
    )


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("audit_log"), nullable=False)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    actor_role: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    before_data: Mapped[Any | None] = mapped_column(JSONB)
    after_data: Mapped[Any | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        _pk("audit_log"),
        _scoped_unique("audit_log"),
        _fk("audit_log", "actor_user_id", "users", "actor"),
        CheckConstraint("btrim(action) <> ''", name="ck_audit_log_action"),
        CheckConstraint("btrim(entity_type) <> ''", name="ck_audit_log_entity_type"),
        Index("ix_audit_log_clinic_at", "clinic_id", "at"),
        Index("ix_audit_log_clinic_entity", "clinic_id", "entity_type", "entity_id"),
    )


class CallAttempt(Base):
    """A staff call about a task and how it ended. Unconfirmed: not in the PRD tables we have."""

    __tablename__ = "call_attempts"
    id: Mapped[uuid.UUID] = _id()
    clinic_id: Mapped[uuid.UUID] = mapped_column(_clinic_fk("call_attempts"), nullable=False)
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    patient_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    called_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        _pk("call_attempts"),
        _scoped_unique("call_attempts"),
        _fk("call_attempts", "task_id", "care_tasks", "task"),
        _fk("call_attempts", "patient_id", "patients", "patient"),
        _fk("call_attempts", "called_by", "users", "called_by"),
        CheckConstraint(
            "outcome IN ('reached', 'no_answer', 'wrong_number', 'call_back_later', 'declined')",
            name="ck_call_attempts_outcome",
        ),
        Index("ix_call_attempts_clinic_task", "clinic_id", "task_id"),
    )
