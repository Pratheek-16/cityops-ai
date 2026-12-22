"""Production LangGraph checkpoint construction."""

from typing import Any

from sqlalchemy.engine import make_url


def create_postgres_checkpointer(database_url: str) -> tuple[Any, Any]:
    """Create and initialize a pooled PostgresSaver for production workflows."""
    url = make_url(database_url)
    if not url.drivername.startswith("postgresql"):
        raise ValueError("Durable workflow checkpoints require a PostgreSQL database URL.")

    conninfo = url.set(drivername="postgresql").render_as_string(hide_password=False)
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    pool = ConnectionPool(
        conninfo,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
        },
        open=False,
    )
    try:
        pool.open(wait=True)
        saver = PostgresSaver(pool)
        saver.setup()
    except Exception:
        pool.close()
        raise
    return saver, pool
