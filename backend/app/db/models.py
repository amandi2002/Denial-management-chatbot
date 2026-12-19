"""SQLAlchemy ORM tables.

Three separate stores:
- policy knowledge base: sources, source_documents, source_versions, chunks, structured_rows, code_records
- past fixes: resolved denials the team has worked before (examples, not policy)
- chat history: conversations and messages
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


# --------------------------------------------------------------------------------------
# Policy knowledge base
# --------------------------------------------------------------------------------------
class SourceRecord(Base):
    """Runtime state of a registry entry from config/sources.yaml."""

    __tablename__ = "sources"
    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    publisher: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(500), default="")
    source_type: Mapped[str] = mapped_column(String(64))
    doc_role: Mapped[str] = mapped_column(String(32))
    priority: Mapped[int] = mapped_column(Integer, default=9)
    ingestion_method: Mapped[str] = mapped_column(String(32))
    license_status: Mapped[str] = mapped_column(String(32))
    payer: Mapped[str] = mapped_column(String(100), default="ANY")
    products: Mapped[list[Any]] = mapped_column(JSON, default=list)
    jurisdictions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    claim_types: Mapped[list[Any]] = mapped_column(JSON, default=list)
    schedule: Mapped[str] = mapped_column(String(32), default="none")
    allowed_domains: Mapped[list[Any]] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    last_validation: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_validation_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class SourceDocument(Base):
    __tablename__ = "source_documents"
    doc_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.source_id"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    policy_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    versions: Mapped[list[SourceVersion]] = relationship(back_populates="document", cascade="all, delete-orphan")


class SourceVersion(Base):
    """Immutable document version. Metadata unknowns are stored as NULL, never guessed."""

    __tablename__ = "source_versions"
    version_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    doc_id: Mapped[str] = mapped_column(ForeignKey("source_documents.doc_id"), index=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    publisher: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str] = mapped_column(String(500))
    policy_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    doc_role: Mapped[str] = mapped_column(String(32))
    payer: Mapped[str] = mapped_column(String(100), default="ANY")
    products: Mapped[list[Any]] = mapped_column(JSON, default=list)
    jurisdictions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    claim_types: Mapped[list[Any]] = mapped_column(JSON, default=list)
    specialties: Mapped[list[Any]] = mapped_column(JSON, default=list)
    topic: Mapped[str | None] = mapped_column(String(100), nullable=True)
    effective_from: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    publication_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    retrieved_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active|superseded|future|retired|unknown_effective
    license_status: Mapped[str] = mapped_column(String(32))
    checksum: Mapped[str] = mapped_column(String(64), index=True)
    raw_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    http_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    access_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline_rules: Mapped[list[Any]] = mapped_column(JSON, default=list)
    extraction_quality: Mapped[str] = mapped_column(String(32), default="ok")  # ok|poor|needs_ocr
    extraction_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    embedding_status: Mapped[str] = mapped_column(String(32), default="pending")  # pending|done|failed
    document: Mapped[SourceDocument] = relationship(back_populates="versions")
    chunks: Mapped[list[Chunk]] = relationship(back_populates="version", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunks"
    chunk_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("source_versions.version_id"), index=True)
    doc_id: Mapped[str] = mapped_column(String(128), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    page_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(300), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    token_estimate: Mapped[int] = mapped_column(Integer)
    codes: Mapped[list[Any]] = mapped_column(JSON, default=list)
    is_table: Mapped[bool] = mapped_column(Boolean, default=False)
    injection_suspected: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[SourceVersion] = relationship(back_populates="chunks")


class StructuredRow(Base):
    """Table rows from CSV/XLSX/PDF tables, stored separately for exact matching."""

    __tablename__ = "structured_rows"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("source_versions.version_id"), index=True)
    sheet: Mapped[str | None] = mapped_column(String(100), nullable=True)
    row_index: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class CodeRecord(Base):
    """Versioned CARC / RARC / group code records. Exact lookup only."""

    __tablename__ = "code_records"
    __table_args__ = (UniqueConstraint("code_type", "code", "version_label"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_type: Mapped[str] = mapped_column(String(16), index=True)  # CARC | RARC | GROUP | ICD-10-CM | CPT | HCPCS | MODIFIER
    code: Mapped[str] = mapped_column(String(16), index=True)
    description: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_from: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    deactivated_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    # Last service date the loaded release covers (e.g. ICD-10-CM October release: through March 31).
    # Outside [effective_from, valid_to] a release-bound code set answers "not verified for this date".
    valid_to: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    version_label: Mapped[str] = mapped_column(String(64))
    source_id: Mapped[str] = mapped_column(String(64))
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    license_status: Mapped[str] = mapped_column(String(32))
    verification_status: Mapped[str] = mapped_column(String(48))  # official | unverified_dev_sample | demo_label
    loaded_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32))  # import | fetch | reindex | report
    source_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="queued")  # queued|running|succeeded|failed|blocked|no_change
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class ReferenceDocument(Base):
    """An original publisher document kept outside the index as a supporting reference
    (e.g. the payer PDF a policy summary was written from). Checksum verified on load."""

    __tablename__ = "reference_documents"
    ref_id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. BC01
    package: Mapped[str] = mapped_column(String(64), index=True)
    publisher: Mapped[str] = mapped_column(String(100))
    payer: Mapped[str] = mapped_column(String(100))
    reference: Mapped[str] = mapped_column(String(100))  # policy / document number
    topic: Mapped[str] = mapped_column(String(300))
    version_label: Mapped[str] = mapped_column(String(200))
    source_pages: Mapped[str | None] = mapped_column(String(200), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)  # relative to the package folder
    pdf_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str] = mapped_column(String(500))
    companion_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_status: Mapped[str] = mapped_column(String(32), default="missing")  # verified | checksum_mismatch | missing
    loaded_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class PolicyNoteLink(Base):
    """Maps an indexed policy summary to its original document, page references and workflows."""

    __tablename__ = "policy_note_links"
    note_id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. BC06
    package: Mapped[str] = mapped_column(String(64), index=True)
    doc_id: Mapped[str] = mapped_column(String(128), index=True)
    ref_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # ReferenceDocument.ref_id
    focus: Mapped[str] = mapped_column(String(300))
    source_pages: Mapped[str | None] = mapped_column(String(200), nullable=True)
    workflows: Mapped[list[Any]] = mapped_column(JSON, default=list)


# --------------------------------------------------------------------------------------
# Past fixes (team history; examples, never policy)
# --------------------------------------------------------------------------------------
class PastFix(Base):
    """One resolved denial: what was wrong, what was done, and how it ended. No patient details."""

    __tablename__ = "past_fixes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fix_ref: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    payer: Mapped[str] = mapped_column(String(100), index=True)  # canonical payer name
    plan_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str | None] = mapped_column(String(8), nullable=True)
    group_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    carc: Mapped[str | None] = mapped_column(String(8), index=True, nullable=True)
    rarcs: Mapped[list[Any]] = mapped_column(JSON, default=list)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    root_cause: Mapped[str] = mapped_column(Text)
    fix_applied: Mapped[str] = mapped_column(Text)
    documents_used: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(String(32))  # paid | partially_paid | upheld | pending
    resolved_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_origin: Mapped[str] = mapped_column(String(16), default="synthetic")  # synthetic | internal
    # Optional claim-line keys. When `procedure` is set the case takes part in exact case matching
    # (payer, plan, workflow, setting, procedure, diagnosis, denial) instead of keyword scoring.
    procedure: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    diagnosis: Mapped[str | None] = mapped_column(String(16), nullable=True)
    modifiers: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)
    workflow: Mapped[str | None] = mapped_column(String(32), nullable=True)  # Laboratory | Family medicine
    setting: Mapped[str | None] = mapped_column(String(32), nullable=True)  # Independent lab | Office lab | PCP office
    service: Mapped[str | None] = mapped_column(String(120), nullable=True)
    linked_note: Mapped[str | None] = mapped_column(String(16), nullable=True)  # review note id, e.g. BC06
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


# --------------------------------------------------------------------------------------
# Chat history
# --------------------------------------------------------------------------------------
class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(120), default="New chat")
    # Payer, plan, codes etc. carried between turns so follow-ups do not need to repeat them.
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    messages: Mapped[list[Message]] = relationship(back_populates="conversation", cascade="all, delete-orphan", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    # Assistant turns only: what the answer was built from, so history renders exactly as first shown.
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    conversation: Mapped[Conversation] = relationship(back_populates="messages")
