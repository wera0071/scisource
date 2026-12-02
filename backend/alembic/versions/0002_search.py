"""Record retrieval configuration and latency."""
import sqlalchemy as sa
from alembic import op

revision = "0002_search"
down_revision = "0001_documents"


def upgrade():
    op.create_table(
        "search_queries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("mode", sa.String, nullable=False),
        sa.Column("document_id", sa.String, sa.ForeignKey("documents.id", ondelete="CASCADE")),
        sa.Column("language", sa.String),
        sa.Column("latency_ms", sa.Float, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("search_queries")
