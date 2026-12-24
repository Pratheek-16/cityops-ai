"""Add composite index on tickets(needs_human, human_decision) for fast /reviews (N7)."""

from alembic import op

revision = "0005_ticket_review_index"
down_revision = "0004_ticket_pending_merge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_tickets_needs_human_decision",
        "tickets",
        ["needs_human", "human_decision"],
    )


def downgrade() -> None:
    op.drop_index("ix_tickets_needs_human_decision", table_name="tickets")
