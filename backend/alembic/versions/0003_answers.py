"""Citation history and invalidation on source deletion."""
import sqlalchemy as sa
from alembic import op

revision = "0003_answers"
down_revision = "0002_search"


def upgrade():
    op.create_table(
        "answers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("document_filter", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE")),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("reason", sa.String),
        sa.Column("model", sa.String, nullable=False),
        sa.Column("latency_ms", sa.Float, nullable=False),
        sa.Column("cost", sa.Float),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "answer_citations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("answer_id", sa.Integer, sa.ForeignKey("answers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_id", sa.String(36), sa.ForeignKey("chunks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page", sa.Integer, nullable=False),
        sa.Column("label", sa.String, nullable=False),
        sa.Column("quote", sa.Text, nullable=False),
    )
    op.create_index("ix_answer_citations_document_id", "answer_citations", ["document_id"])
    # A claim may have citations to multiple documents. If any disappears, discard
    # the complete cached answer (including its other citations) atomically.
    delete = """DELETE FROM answers WHERE id IN
        (SELECT answer_id FROM answer_citations WHERE document_id = OLD.id);"""
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"""CREATE FUNCTION invalidate_cited_answers() RETURNS trigger AS $$
                    BEGIN {delete} RETURN OLD; END; $$ LANGUAGE plpgsql""")
        op.execute("""CREATE TRIGGER invalidate_answers BEFORE DELETE ON documents
                    FOR EACH ROW EXECUTE FUNCTION invalidate_cited_answers()""")
    else:
        op.execute(f"""CREATE TRIGGER invalidate_answers BEFORE DELETE ON documents
                    FOR EACH ROW BEGIN {delete} END""")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER invalidate_answers ON documents")
        op.execute("DROP FUNCTION invalidate_cited_answers()")
    else:
        op.execute("DROP TRIGGER invalidate_answers")
    op.drop_table("answer_citations")
    op.drop_table("answers")
