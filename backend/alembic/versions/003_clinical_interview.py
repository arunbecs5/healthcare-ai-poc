"""Clinical interview demonstration fields and summary tables."""

from alembic import op
import sqlalchemy as sa

revision = "003_clinical_interview"
down_revision = "002_consultations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("consultations", sa.Column("demo_patient", sa.String(120), nullable=False, server_default="DEMO-PATIENT"))
    op.add_column("consultations", sa.Column("language", sa.String(16), nullable=False, server_default="en"))
    op.add_column("consultations", sa.Column("encrypted_chief_complaint", sa.Text(), nullable=True))
    op.add_column("consultations", sa.Column("summary_status", sa.String(32), nullable=False, server_default="none"))
    op.create_index("ix_consultations_summary_status", "consultations", ["summary_status"])

    op.create_table(
        "consultation_summaries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("consultation_id", sa.Uuid(), sa.ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("provider_name", sa.String(120), nullable=True),
        sa.Column("model_name", sa.String(200), nullable=True),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("consultation_id"),
    )
    op.create_table(
        "consultation_summary_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("summary_id", sa.Uuid(), sa.ForeignKey("consultation_summaries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=False),
        sa.Column("edited_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_consultation_summary_versions_summary_id", "consultation_summary_versions", ["summary_id"])
    op.create_table(
        "consultation_safety_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("consultation_id", sa.Uuid(), sa.ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule_id", sa.String(80), nullable=False),
        sa.Column("encrypted_trigger", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_consultation_safety_events_consultation_id", "consultation_safety_events", ["consultation_id"])


def downgrade() -> None:
    op.drop_table("consultation_safety_events")
    op.drop_table("consultation_summary_versions")
    op.drop_table("consultation_summaries")
    op.drop_index("ix_consultations_summary_status", table_name="consultations")
    op.drop_column("consultations", "summary_status")
    op.drop_column("consultations", "encrypted_chief_complaint")
    op.drop_column("consultations", "language")
    op.drop_column("consultations", "demo_patient")
