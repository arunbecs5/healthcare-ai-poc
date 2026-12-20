"""Voice consultation timestamps and preserved generated summaries."""

from alembic import op
import sqlalchemy as sa

revision = "004_voice_consultation"
down_revision = "003_clinical_interview"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("consultations", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("consultations", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("consultation_messages", sa.Column("extra_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("consultation_summaries", sa.Column("encrypted_generated_payload", sa.Text(), nullable=True))
    op.add_column("consultation_summaries", sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("consultation_summaries", sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True))
    op.add_column("consultation_summaries", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("consultation_summaries", "reviewed_at")
    op.drop_column("consultation_summaries", "reviewed_by")
    op.drop_column("consultation_summaries", "generated_at")
    op.drop_column("consultation_summaries", "encrypted_generated_payload")
    op.drop_column("consultation_messages", "extra_metadata")
    op.drop_column("consultations", "completed_at")
    op.drop_column("consultations", "started_at")
