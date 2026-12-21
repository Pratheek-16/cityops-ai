"""Scope external complaint IDs to their source channel.

Revision ID: 0002_channel_scoped_external_id
Revises: 0001_initial_schema
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002_channel_scoped_external_id"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint("tickets_external_id_key", "tickets", type_="unique")
    op.create_unique_constraint(
        "uq_ticket_source_external_id", "tickets", ["source", "external_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_ticket_source_external_id", "tickets", type_="unique")
    op.create_unique_constraint("tickets_external_id_key", "tickets", ["external_id"])
