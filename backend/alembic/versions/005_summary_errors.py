"""Persist summary generation error categories."""

from alembic import op
import sqlalchemy as sa

revision = "005_summary_errors"
down_revision = "004_voice_consultation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("consultations", sa.Column("summary_error_category", sa.String(length=40), nullable=True))
    op.add_column("consultations", sa.Column("summary_error_detail", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("consultations", "summary_error_detail")
    op.drop_column("consultations", "summary_error_category")
