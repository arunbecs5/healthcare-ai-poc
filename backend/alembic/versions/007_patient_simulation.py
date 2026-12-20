"""Patient simulation cases, sessions, and messages."""

from alembic import op
import sqlalchemy as sa

revision = "007_patient_simulation"
down_revision = "006_consultation_language"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "patient_simulation_cases",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("case_name", sa.String(160), nullable=False),
        sa.Column("difficulty_level", sa.String(32), nullable=False),
        sa.Column("patient_name", sa.String(160), nullable=False),
        sa.Column("patient_age", sa.Integer(), nullable=False),
        sa.Column("patient_gender", sa.String(40), nullable=False),
        sa.Column("visible_description", sa.Text(), nullable=False),
        sa.Column("encrypted_hidden_case_context", sa.Text(), nullable=False),
        sa.Column("encrypted_patient_persona", sa.Text(), nullable=False),
        sa.Column("encrypted_expected_diagnosis", sa.Text(), nullable=False),
        sa.Column("encrypted_evaluation_rubric", sa.Text(), nullable=False),
        sa.Column("specialty", sa.String(80), nullable=False),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_patient_simulation_cases_case_name", "patient_simulation_cases", ["case_name"], unique=True)
    op.create_index("ix_patient_simulation_cases_difficulty_level", "patient_simulation_cases", ["difficulty_level"])

    op.create_table(
        "patient_simulation_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("doctor_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("case_id", sa.Uuid(), sa.ForeignKey("patient_simulation_cases.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_patient_simulation_sessions_doctor_user_id", "patient_simulation_sessions", ["doctor_user_id"])
    op.create_index("ix_patient_simulation_sessions_case_id", "patient_simulation_sessions", ["case_id"])
    op.create_index("ix_patient_simulation_sessions_status", "patient_simulation_sessions", ["status"])

    op.create_table(
        "patient_simulation_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("patient_simulation_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("encrypted_message", sa.Text(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "sequence_number", name="uq_patient_simulation_message_sequence"),
    )
    op.create_index("ix_patient_simulation_messages_session_id", "patient_simulation_messages", ["session_id"])


def downgrade() -> None:
    op.drop_table("patient_simulation_messages")
    op.drop_table("patient_simulation_sessions")
    op.drop_table("patient_simulation_cases")
