"""Documents, per-page chunks and retrieval indexes."""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0001_documents"
down_revision = None


def upgrade():
    postgres = op.get_bind().dialect.name == "postgresql"
    if postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("embedding_profile", sa.Text()),
        sa.Column("language", sa.String(8)),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_documents_status", "documents", ["status"])
    op.create_table(
        "chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384) if postgres else sa.JSON(), nullable=False),
    )
    op.create_index("ix_chunks_document_position", "chunks", ["document_id", "position"], unique=True)
    if postgres:
        op.execute("CREATE INDEX ix_chunks_cosine ON chunks USING hnsw (embedding vector_cosine_ops)")
        for config in ("english", "russian"):
            op.execute(f"CREATE INDEX ix_chunks_{config} ON chunks USING gin(to_tsvector('{config}'::regconfig, text))")


def downgrade():
    op.drop_table("chunks")
    op.drop_table("documents")
