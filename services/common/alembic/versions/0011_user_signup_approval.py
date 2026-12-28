"""Add full_name and pending_approval columns to users for self-service signup."""

import sqlalchemy as sa
from alembic import op

revision = "0011_user_signup_approval"
down_revision = "0010_audit_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("full_name", sa.String(length=128), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "pending_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "pending_approval")
    op.drop_column("users", "full_name")
