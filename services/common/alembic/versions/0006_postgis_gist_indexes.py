"""Create PostGIS GiST spatial indexes on PostgreSQL (G4)."""

from alembic import op

revision = "0006_postgis_gist_indexes"
down_revision = "0005_ticket_review_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("CREATE INDEX IF NOT EXISTS ix_wards_geom_gist ON wards USING GIST (geom)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sensitive_places_geom_gist "
        "ON sensitive_places USING GIST (geom)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_incidents_geom_gist ON incidents USING GIST (geom)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_tickets_geom_gist ON tickets USING GIST (geom)")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_tickets_geom_gist")
    op.execute("DROP INDEX IF EXISTS ix_incidents_geom_gist")
    op.execute("DROP INDEX IF EXISTS ix_sensitive_places_geom_gist")
    op.execute("DROP INDEX IF EXISTS ix_wards_geom_gist")
