"""Add a stable ingestion id for at-least-once worker idempotency.

Revision ID: 0003_ticket_ingestion_id
Revises: 0002_channel_scoped_external_id
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0003_ticket_ingestion_id"
down_revision: str | None = "0002_channel_scoped_external_id"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("ingestion_id", sa.String(length=64), nullable=True))
    op.create_unique_constraint("uq_ticket_ingestion_id", "tickets", ["ingestion_id"])


def downgrade() -> None:
    op.drop_constraint("uq_ticket_ingestion_id", "tickets", type_="unique")
    op.drop_column("tickets", "ingestion_id")
