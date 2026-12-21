"""Initial schema with PostGIS tables and GiST indexes.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "wards",
        sa.Column("ward_id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("population", sa.Integer(), nullable=True),
        sa.Column("geom", sa.Text(), nullable=False),
    )

    op.create_table(
        "sensitive_places",
        sa.Column("place_id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("place_type", sa.String(64), nullable=False),
        sa.Column("ward_id", sa.String(32), sa.ForeignKey("wards.ward_id"), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geom", sa.Text(), nullable=False),
    )

    op.create_table(
        "incidents",
        sa.Column("incident_id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("department", sa.String(64), nullable=True),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("report_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("ward_id", sa.String(32), sa.ForeignKey("wards.ward_id"), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geom", sa.Text(), nullable=False),
        sa.Column("priority_reasons", sa.JSON(), nullable=False),
        sa.Column("cited_policy", sa.JSON(), nullable=True),
        sa.Column("sla_due_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "tickets",
        sa.Column("ticket_id", sa.String(36), primary_key=True),
        sa.Column("external_id", sa.String(64), unique=True, nullable=True),
        sa.Column(
            "incident_id",
            sa.String(36),
            sa.ForeignKey("incidents.incident_id"),
            nullable=True,
        ),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("masked_text", sa.Text(), nullable=False),
        sa.Column("detected_language", sa.String(16), nullable=False),
        sa.Column("english_translation", sa.Text(), nullable=False),
        sa.Column("translation_is_machine", sa.Boolean(), nullable=False),
        sa.Column("category", sa.String(64), nullable=True),
        sa.Column("category_confidence", sa.Float(), nullable=True),
        sa.Column("department", sa.String(64), nullable=True),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("ward_id", sa.String(32), sa.ForeignKey("wards.ward_id"), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geom", sa.Text(), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False),
        sa.Column("needs_human", sa.Boolean(), nullable=False),
        sa.Column("human_decision", sa.String(32), nullable=True),
        sa.Column("audit_log", sa.JSON(), nullable=False),
        sa.Column("reported_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "sensor_events",
        sa.Column("event_id", sa.String(36), primary_key=True),
        sa.Column("sensor_id", sa.String(64), nullable=False),
        sa.Column("sensor_type", sa.String(32), nullable=False),
        sa.Column("ward_id", sa.String(32), sa.ForeignKey("wards.ward_id"), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("metric_name", sa.String(64), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("is_anomaly", sa.Boolean(), nullable=False),
        sa.Column("anomaly_reason", sa.String(256), nullable=True),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "policy_documents",
        sa.Column("policy_id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("department", sa.String(64), nullable=False),
        sa.Column("section", sa.String(64), nullable=False),
        sa.Column("effective_date", sa.String(32), nullable=False),
        sa.Column("version", sa.String(16), nullable=False),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "briefings",
        sa.Column("briefing_id", sa.String(36), primary_key=True),
        sa.Column("briefing_date", sa.String(16), nullable=False, unique=True),
        sa.Column("summary_markdown", sa.Text(), nullable=False),
        sa.Column("html_path", sa.String(256), nullable=True),
        sa.Column("pdf_path", sa.String(256), nullable=True),
        sa.Column("fact_check_passed", sa.Boolean(), nullable=False),
        sa.Column("metrics_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    if is_pg:
        op.execute(
            "ALTER TABLE wards ALTER COLUMN geom TYPE geometry(Polygon, 4326) USING ST_GeomFromText(geom, 4326)"
        )
        op.execute(
            "ALTER TABLE sensitive_places ALTER COLUMN geom TYPE geometry(Point, 4326) USING ST_GeomFromText(geom, 4326)"
        )
        op.execute(
            "ALTER TABLE incidents ALTER COLUMN geom TYPE geometry(Point, 4326) USING ST_GeomFromText(geom, 4326)"
        )
        op.execute(
            "ALTER TABLE tickets ALTER COLUMN geom TYPE geometry(Point, 4326) USING ST_GeomFromText(geom, 4326)"
        )
        op.execute("CREATE INDEX ix_wards_geom ON wards USING GIST (geom)")
        op.execute(
            "CREATE INDEX ix_sensitive_places_geom ON sensitive_places USING GIST (geom)"
        )
        op.execute("CREATE INDEX ix_incidents_geom ON incidents USING GIST (geom)")
        op.execute("CREATE INDEX ix_tickets_geom ON tickets USING GIST (geom)")


def downgrade() -> None:
    op.drop_table("briefings")
    op.drop_table("policy_documents")
    op.drop_table("sensor_events")
    op.drop_table("tickets")
    op.drop_table("incidents")
    op.drop_table("sensitive_places")
    op.drop_table("wards")
