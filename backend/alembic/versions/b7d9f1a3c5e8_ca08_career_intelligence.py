"""CA-08 AI career intelligence & RAG: consent, knowledge base, résumé, ATS, proof, roadmaps

Revision ID: b7d9f1a3c5e8
Revises: a3c5e7f9b1d2
Create Date: 2026-12-01

Why: CA-08 (flags AI_CAREER_INTELLIGENCE_ENABLED + AI_CAREER_INTELLIGENCE_TENANT_IDS,
default off) needs recorded AI consent, institute knowledge documents with their
extracted chunks, citation/grounding records for mentor answers, structured
résumé drafts, ATS analyses, proof-score history and roadmaps.

What upgrade does (additive only; no existing table, column or row is touched)
  Eight new tenant-scoped tables, each with ENABLE + FORCE ROW LEVEL SECURITY and
  the standard ``tenant_isolation`` policy on app.current_tenant_id():
    career_ai_consents, career_knowledge_documents, career_knowledge_chunks,
    career_message_annotations, career_resume_drafts, career_ats_analyses,
    career_proof_assessments, career_roadmaps.
  Student-owned tables use the composite FK (student_id, tenant_id) ->
  users(id, tenant_id) ON DELETE CASCADE; chunks use (document_id, tenant_id) ->
  career_knowledge_documents(id, tenant_id) ON DELETE CASCADE.

Privileges: app_user receives table and sequence privileges through the
owner's ALTER DEFAULT PRIVILEGES (scripts/app_role.template.sql), as for every
earlier table.

Downgrade
  Drops the eight tables and their policies. All CA-08 data (consent records,
  knowledge-document metadata and chunks, citations, résumé drafts, ATS
  analyses, proof history, roadmaps) is lost; Qdrant vectors are NOT removed by
  a downgrade (delete the documents through the API first, or drop the CA-08
  collection). No other data is affected.
"""

from alembic import op
import sqlalchemy as sa

revision = "b7d9f1a3c5e8"
down_revision = "a3c5e7f9b1d2"
branch_labels = None
depends_on = None

_RLS_TABLES = (
    "career_ai_consents",
    "career_knowledge_documents",
    "career_knowledge_chunks",
    "career_message_annotations",
    "career_resume_drafts",
    "career_ats_analyses",
    "career_proof_assessments",
    "career_roadmaps",
)


def _now():
    return sa.text("now()") if op.get_bind().dialect.name == "postgresql" else sa.text("CURRENT_TIMESTAMP")


def _tenant():
    return sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)


def _student_fk(name: str):
    return sa.ForeignKeyConstraint(
        ["student_id", "tenant_id"], ["users.id", "users.tenant_id"], ondelete="CASCADE", name=name
    )


def _ts(name: str, nullable: bool = False):
    if nullable:
        return sa.Column(name, sa.DateTime(timezone=True), nullable=True)
    return sa.Column(name, sa.DateTime(timezone=True), server_default=_now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "career_ai_consents",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("notice_version", sa.String(20), nullable=False),
        sa.Column("ai_processing", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("profile_context", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts("granted_at", True),
        _ts("revoked_at", True),
        _ts("created_at"),
        _ts("updated_at"),
        _student_fk("fk_career_ai_consents_student_tenant"),
        sa.UniqueConstraint("student_id", name="uq_career_ai_consents_student"),
    )
    op.create_index("ix_career_ai_consents_tenant_id", "career_ai_consents", ["tenant_id"])

    op.create_table(
        "career_knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("file_type", sa.String(10), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_path", sa.String(300), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="uploaded"),
        sa.Column("error_message", sa.String(500), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("char_count", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processing_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embed_model", sa.String(120), nullable=True),
        sa.Column("embed_collection", sa.String(160), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uploaded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        _ts("indexed_at", True),
        sa.UniqueConstraint("id", "tenant_id", name="uq_career_knowledge_documents_id_tenant"),
        sa.UniqueConstraint("tenant_id", "sha256", name="uq_career_knowledge_documents_tenant_sha"),
    )
    op.create_index("ix_career_knowledge_documents_tenant_id", "career_knowledge_documents", ["tenant_id"])
    op.create_index(
        "ix_career_knowledge_documents_tenant_status", "career_knowledge_documents", ["tenant_id", "status"]
    )

    op.create_table(
        "career_knowledge_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("section", sa.String(200), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "tenant_id"],
            ["career_knowledge_documents.id", "career_knowledge_documents.tenant_id"],
            ondelete="CASCADE",
            name="fk_career_knowledge_chunks_document_tenant",
        ),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_career_knowledge_chunks_doc_index"),
    )
    op.create_index("ix_career_knowledge_chunks_tenant_id", "career_knowledge_chunks", ["tenant_id"])
    op.create_index("ix_career_knowledge_chunks_document_id", "career_knowledge_chunks", ["document_id"])

    op.create_table(
        "career_message_annotations",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column(
            "message_id", sa.Integer(), sa.ForeignKey("mentor_messages.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("grounding", sa.String(20), nullable=False),
        sa.Column("citations", sa.JSON(), nullable=False),
        sa.Column("quality_flags", sa.JSON(), nullable=False),
        sa.Column("used_profile_context", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts("created_at"),
        sa.UniqueConstraint("message_id", name="uq_career_message_annotations_message"),
    )
    op.create_index("ix_career_message_annotations_tenant_id", "career_message_annotations", ["tenant_id"])

    op.create_table(
        "career_resume_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("target_role", sa.String(120), nullable=True),
        sa.Column("template", sa.String(30), nullable=False, server_default="classic"),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        _ts("created_at"),
        _ts("updated_at"),
        _student_fk("fk_career_resume_drafts_student_tenant"),
    )
    op.create_index("ix_career_resume_drafts_tenant_id", "career_resume_drafts", ["tenant_id"])
    op.create_index("ix_career_resume_drafts_tenant_student", "career_resume_drafts", ["tenant_id", "student_id"])

    op.create_table(
        "career_ats_analyses",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column(
            "resume_draft_id",
            sa.Integer(),
            sa.ForeignKey("career_resume_drafts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("drive_id", sa.Integer(), sa.ForeignKey("drives.id", ondelete="SET NULL"), nullable=True),
        sa.Column("job_title", sa.String(200), nullable=False),
        sa.Column("job_description", sa.Text(), nullable=False),
        sa.Column("method_version", sa.String(20), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("ai_advice", sa.JSON(), nullable=True),
        _ts("created_at"),
        _student_fk("fk_career_ats_analyses_student_tenant"),
    )
    op.create_index("ix_career_ats_analyses_tenant_id", "career_ats_analyses", ["tenant_id"])
    op.create_index("ix_career_ats_analyses_tenant_student", "career_ats_analyses", ["tenant_id", "student_id"])

    op.create_table(
        "career_proof_assessments",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("method_version", sa.String(20), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        _ts("created_at"),
        _student_fk("fk_career_proof_assessments_student_tenant"),
    )
    op.create_index("ix_career_proof_assessments_tenant_id", "career_proof_assessments", ["tenant_id"])
    op.create_index(
        "ix_career_proof_assessments_tenant_student", "career_proof_assessments", ["tenant_id", "student_id"]
    )

    op.create_table(
        "career_roadmaps",
        sa.Column("id", sa.Integer(), primary_key=True),
        _tenant(),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("goal_key", sa.String(60), nullable=True),
        sa.Column("goal_title", sa.String(120), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("method_version", sa.String(20), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        _ts("created_at"),
        _ts("updated_at"),
        _student_fk("fk_career_roadmaps_student_tenant"),
    )
    op.create_index("ix_career_roadmaps_tenant_id", "career_roadmaps", ["tenant_id"])
    op.create_index("ix_career_roadmaps_tenant_student", "career_roadmaps", ["tenant_id", "student_id"])

    if op.get_bind().dialect.name != "postgresql":
        return
    for table in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
                FOR ALL
                USING (tenant_id = app.current_tenant_id())
                WITH CHECK (tenant_id = app.current_tenant_id())
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in _RLS_TABLES:
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    # Children before parents (FK order).
    for table in (
        "career_roadmaps",
        "career_proof_assessments",
        "career_ats_analyses",
        "career_resume_drafts",
        "career_message_annotations",
        "career_knowledge_chunks",
        "career_knowledge_documents",
        "career_ai_consents",
    ):
        op.drop_table(table)
