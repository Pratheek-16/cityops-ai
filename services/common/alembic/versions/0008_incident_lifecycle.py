"""Add incident lifecycle columns, incident_events, and work_orders tables (R3 3.1)."""

import sqlalchemy as sa
from alembic import op

revision = "0008_incident_lifecycle"
down_revision = "0007_users_table"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incidents", sa.Column("assigned_team", sa.String(length=128), nullable=True))
    op.add_column("incidents", sa.Column("assignee", sa.String(length=128), nullable=True))
    op.add_column("incidents", sa.Column("eta_at", sa.DateTime(), nullable=True))
    op.add_column("incidents", sa.Column("first_response_at", sa.DateTime(), nullable=True))
    op.add_column("incidents", sa.Column("resolved_at", sa.DateTime(), nullable=True))
    op.add_column("incidents", sa.Column("closed_at", sa.DateTime(), nullable=True))
    op.add_column("incidents", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.add_column(
        "incidents",
        sa.Column("reopened_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("incidents", sa.Column("recurrence_of", sa.String(length=36), nullable=True))
    op.create_index("ix_incidents_recurrence_of", "incidents", ["recurrence_of"])

    op.create_table(
        "incident_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("incident_id", sa.String(length=36), sa.ForeignKey("incidents.incident_id"), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=255), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_incident_events_incident_id", "incident_events", ["incident_id"])
    op.create_index("ix_incident_events_created_at", "incident_events", ["created_at"])

    op.create_table(
        "work_orders",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("incident_id", sa.String(length=36), sa.ForeignKey("incidents.incident_id"), nullable=False),
        sa.Column("department", sa.String(length=64), nullable=False),
        sa.Column("assignee", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("eta_at", sa.DateTime(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("completion_note", sa.Text(), nullable=True),
        sa.Column("completion_asset_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_work_orders_incident_id", "work_orders", ["incident_id"])
    op.create_index("ix_work_orders_department", "work_orders", ["department"])
    op.create_index("ix_work_orders_status", "work_orders", ["status"])


def downgrade() -> None:
    op.drop_table("work_orders")
    op.drop_table("incident_events")
    op.drop_index("ix_incidents_recurrence_of", table_name="incidents")
    for col in (
        "recurrence_of",
        "reopened_count",
        "resolution_note",
        "closed_at",
        "resolved_at",
        "first_response_at",
        "eta_at",
        "assignee",
        "assigned_team",
    ):
        op.drop_column("incidents", col)
