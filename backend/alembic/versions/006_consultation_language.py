"""Store consultation language preference and detection metadata."""

from alembic import op
import sqlalchemy as sa

revision = "006_consultation_language"
down_revision = "005_summary_errors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("consultations", sa.Column("preferred_language", sa.String(length=16), nullable=True))
    op.add_column("consultations", sa.Column("language_detection_method", sa.String(length=40), nullable=True))
    op.add_column("consultations", sa.Column("language_detection_confidence", sa.Float(), nullable=True))
    op.add_column("consultations", sa.Column("summary_language", sa.String(length=16), nullable=False, server_default="en"))
    op.execute("UPDATE consultations SET preferred_language = language WHERE preferred_language IS NULL")


def downgrade() -> None:
    op.drop_column("consultations", "summary_language")
    op.drop_column("consultations", "language_detection_confidence")
    op.drop_column("consultations", "language_detection_method")
    op.drop_column("consultations", "preferred_language")
