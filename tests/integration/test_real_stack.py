"""Real-stack integration tests for CI (PostGIS, Redis, Qdrant, Redpanda).

Run with:
    pytest -m integration
"""

import pytest
import redis
import sqlalchemy as sa
from qdrant_client import QdrantClient

from services.common.config import get_settings
from services.common.vector_store import QdrantVectorStore


@pytest.mark.integration
def test_postgis_gist_indexes_and_redis_qdrant_live() -> None:
    settings = get_settings()
    engine = sa.create_engine(settings.database_url)
    with engine.connect() as conn:
        rows = conn.execute(
            sa.text("SELECT indexname FROM pg_indexes WHERE indexname LIKE '%_geom_gist'")
        ).fetchall()
        names = {r[0] for r in rows}
        expected = {
            "ix_wards_geom_gist",
            "ix_sensitive_places_geom_gist",
            "ix_incidents_geom_gist",
            "ix_tickets_geom_gist",
        }
        assert expected <= names, f"Missing GiST indexes: {expected - names}"

        # Confirm explicit SRID 4326 point round-trips cleanly
        srid = conn.execute(
            sa.text("SELECT ST_SRID(ST_SetSRID(ST_MakePoint(83.3, 17.7), 4326))")
        ).scalar()
        assert srid == 4326

    r = redis.from_url(settings.redis_url)
    assert r.ping() is True

    qc = QdrantClient(url=settings.qdrant_url)
    store = QdrantVectorStore(vector_size=4, client=qc)
    assert store.search("ci_integration_smoke", [0.1, 0.2, 0.3, 0.4], limit=5) == []
