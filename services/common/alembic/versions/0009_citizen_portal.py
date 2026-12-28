"""Create citizen portal tables: citizens, recovery codes, complaints, notifications (R3 4.1-4.5)."""

import sqlalchemy as sa
from alembic import op

revision = "0009_citizen_portal"
down_revision = "0008_incident_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "citizens",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("login_id", sa.String(length=255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=True),
        sa.Column("preferred_language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_citizens_login_id", "citizens", ["login_id"], unique=True)

    op.create_table(
        "citizen_recovery_codes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("citizen_id", sa.String(length=36), sa.ForeignKey("citizens.id"), nullable=False),
        sa.Column("code_hash", sa.String(length=512), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_citizen_recovery_codes_citizen_id", "citizen_recovery_codes", ["citizen_id"])

    op.create_table(
        "citizen_complaints",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("citizen_id", sa.String(length=36), sa.ForeignKey("citizens.id"), nullable=True),
        sa.Column("tracking_code", sa.String(length=16), nullable=False, unique=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("language_hint", sa.String(length=8), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("ticket_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_citizen_complaints_citizen_id", "citizen_complaints", ["citizen_id"])
    op.create_index("ix_citizen_complaints_tracking_code", "citizen_complaints", ["tracking_code"], unique=True)

    op.create_table(
        "citizen_notifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("citizen_id", sa.String(length=36), sa.ForeignKey("citizens.id"), nullable=False),
        sa.Column("ticket_id", sa.String(length=36), nullable=True),
        sa.Column("incident_id", sa.String(length=36), nullable=True),
        sa.Column("source_event_id", sa.String(length=64), nullable=False),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("citizen_id", "source_event_id", "type", name="uq_citizen_notif_event_type"),
    )
    op.create_index("ix_citizen_notifications_citizen_id", "citizen_notifications", ["citizen_id"])


def downgrade() -> None:
    op.drop_table("citizen_notifications")
    op.drop_table("citizen_complaints")
    op.drop_table("citizen_recovery_codes")
    op.drop_table("citizens")
