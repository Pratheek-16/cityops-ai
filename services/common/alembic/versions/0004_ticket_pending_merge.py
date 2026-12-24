"""Add pending_merge_of column to tickets for gray-zone duplicate review (R5/B9)."""

import sqlalchemy as sa
from alembic import op

revision = "0004_ticket_pending_merge"
down_revision = "0003_ticket_ingestion_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("pending_merge_of", sa.String(length=36), nullable=True))
    op.create_index("ix_tickets_pending_merge_of", "tickets", ["pending_merge_of"])


def downgrade() -> None:
    op.drop_index("ix_tickets_pending_merge_of", table_name="tickets")
    op.drop_column("tickets", "pending_merge_of")
