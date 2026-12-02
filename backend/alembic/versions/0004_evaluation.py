"""Persist evaluation configuration and measurements."""
import sqlalchemy as sa
from alembic import op

revision = "0004_evaluation"
down_revision = "0003_answers"


def upgrade():
    op.create_table("evaluation_runs",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("status", sa.String(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("config", sa.JSON(), nullable=False),
                    sa.Column("result", sa.JSON()),
                    sa.Column("error", sa.String()))


def downgrade():
    op.drop_table("evaluation_runs")
