"""CA-08 AI Career Intelligence & RAG ORM models.

Every table is tenant-scoped (``tenant_id`` + FORCE ROW LEVEL SECURITY with the
standard ``tenant_isolation`` policy on Postgres, migration b7d9f1a3c5e8).
Student-owned rows use the composite foreign key (student_id, tenant_id) ->
users(id, tenant_id), so a row can never point at a student of another
institute and leaves with its student (CASCADE).

Reuse, not duplication: student facts stay in the existing skills / projects /
internships / ECA / CA-06 profile tables; conversations stay in
``mentor_conversations`` / ``mentor_messages`` (CA-08 only adds the citation
and grounding side table ``career_message_annotations``). JSON columns hold
small, bounded, structured results (dimensions, evidence lists, sections).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _student_fk(name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["student_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE", name=name
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CareerAIConsent(Base):
    """One row per student: the current AI consent state (history in audit_logs)."""

    __tablename__ = "career_ai_consents"
    __table_args__ = (
        _student_fk("fk_career_ai_consents_student_tenant"),
        UniqueConstraint("student_id", name="uq_career_ai_consents_student"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    # Notice version the student agreed to (a new notice version = re-consent).
    notice_version: Mapped[str] = mapped_column(String(20), nullable=False)
    # Questions / résumé text may be sent to the configured external LLM provider.
    ai_processing: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # The student's own profile records may be included in those prompts.
    profile_context: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CareerKnowledgeDocument(Base):
    """An institute-approved knowledge document (metadata + processing state).

    Status: uploaded -> processing -> indexed | failed (extraction failures are
    ``failed`` immediately and are never indexed). Deleting removes the vectors
    first, then this row (its chunks cascade).
    """

    __tablename__ = "career_knowledge_documents"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_career_knowledge_documents_id_tenant"),
        UniqueConstraint("tenant_id", "sha256", name="uq_career_knowledge_documents_tenant_sha"),
        Index("ix_career_knowledge_documents_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Private storage object path when Supabase Storage is configured, else NULL.
    storage_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="uploaded")
    # Content-free, user-safe failure reason (never a stack trace).
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Bumped on every (re)index so a stale job can never overwrite a newer one.
    processing_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embed_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embed_collection: Mapped[str | None] = mapped_column(String(160), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CareerKnowledgeChunk(Base):
    """One extracted text chunk of a document, with its provenance."""

    __tablename__ = "career_knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "tenant_id"],
            ["career_knowledge_documents.id", "career_knowledge_documents.tenant_id"],
            ondelete="CASCADE",
            name="fk_career_knowledge_chunks_document_tenant",
        ),
        UniqueConstraint("document_id", "chunk_index", name="uq_career_knowledge_chunks_doc_index"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class CareerMessageAnnotation(Base):
    """Citations + grounding label of one CA-08 mentor answer."""

    __tablename__ = "career_message_annotations"
    __table_args__ = (UniqueConstraint("message_id", name="uq_career_message_annotations_message"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("mentor_messages.id", ondelete="CASCADE"), nullable=False)
    # grounded | general | insufficient
    grounding: Mapped[str] = mapped_column(String(20), nullable=False)
    citations: Mapped[Any] = mapped_column(JSON, nullable=False)
    # Content-free quality flags (e.g. dropped_invalid_citations, no_passages).
    quality_flags: Mapped[Any] = mapped_column(JSON, nullable=False)
    used_profile_context: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = _created()


class CareerResumeDraft(Base):
    """A structured, editable résumé (one row per version)."""

    __tablename__ = "career_resume_drafts"
    __table_args__ = (
        _student_fk("fk_career_resume_drafts_student_tenant"),
        Index("ix_career_resume_drafts_tenant_student", "tenant_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    target_role: Mapped[str | None] = mapped_column(String(120), nullable=True)
    template: Mapped[str] = mapped_column(String(30), nullable=False, default="classic")
    # Ordered list of sections, each with items carrying their source/confirmation.
    sections: Mapped[Any] = mapped_column(JSON, nullable=False)
    # Optimistic concurrency: every save sends the version it edited.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CareerATSAnalysis(Base):
    """One résumé-vs-job-description analysis (private to the student)."""

    __tablename__ = "career_ats_analyses"
    __table_args__ = (
        _student_fk("fk_career_ats_analyses_student_tenant"),
        Index("ix_career_ats_analyses_tenant_student", "tenant_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    resume_draft_id: Mapped[int | None] = mapped_column(
        ForeignKey("career_resume_drafts.id", ondelete="SET NULL"), nullable=True
    )
    drive_id: Mapped[int | None] = mapped_column(ForeignKey("drives.id", ondelete="SET NULL"), nullable=True)
    job_title: Mapped[str] = mapped_column(String(200), nullable=False)
    job_description: Mapped[str] = mapped_column(Text, nullable=False)
    method_version: Mapped[str] = mapped_column(String(20), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    result: Mapped[Any] = mapped_column(JSON, nullable=False)
    # Optional, clearly labelled LLM advice (null = not requested / unavailable).
    ai_advice: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = _created()


class CareerProofAssessment(Base):
    """A saved proof-score assessment (history; visible to the student only)."""

    __tablename__ = "career_proof_assessments"
    __table_args__ = (
        _student_fk("fk_career_proof_assessments_student_tenant"),
        Index("ix_career_proof_assessments_tenant_student", "tenant_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    method_version: Mapped[str] = mapped_column(String(20), nullable=False)
    # Hash of the evidence used, so an unchanged profile does not add history rows.
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[Any] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = _created()


class CareerRoadmap(Base):
    """A student's editable learning roadmap for one career goal."""

    __tablename__ = "career_roadmaps"
    __table_args__ = (
        _student_fk("fk_career_roadmaps_student_tenant"),
        Index("ix_career_roadmaps_tenant_student", "tenant_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, nullable=False)
    goal_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    goal_title: Mapped[str] = mapped_column(String(120), nullable=False)
    # active | archived
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    method_version: Mapped[str] = mapped_column(String(20), nullable=False)
    # Milestones -> tasks, each with a stable key, source and done flag.
    plan: Mapped[Any] = mapped_column(JSON, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


CAREER_RLS_TABLES = (
    "career_ai_consents",
    "career_knowledge_documents",
    "career_knowledge_chunks",
    "career_message_annotations",
    "career_resume_drafts",
    "career_ats_analyses",
    "career_proof_assessments",
    "career_roadmaps",
)
