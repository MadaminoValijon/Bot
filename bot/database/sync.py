from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


def _load_psycopg2() -> Any:
    try:
        import psycopg2  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "psycopg2 is required for sync DB connection. Install 'psycopg2-binary'."
        ) from exc
    return psycopg2


DB_CONFIG = {
    "host": os.getenv("PGHOST", os.getenv("POSTGRES_HOST", "localhost")),
    "port": int(os.getenv("PGPORT", os.getenv("POSTGRES_PORT", "5432"))),
    "database": os.getenv("PGDATABASE", os.getenv("POSTGRES_DB", "anime_bot")),
    "user": os.getenv("PGUSER", os.getenv("POSTGRES_USER", "postgres")),
    "password": os.getenv("PGPASSWORD", os.getenv("POSTGRES_PASSWORD", "")),
}


def get_db_connection() -> Any:
    """Create sync PostgreSQL connection via DATABASE_URL or DB_CONFIG."""
    try:
        database_url = os.getenv("DATABASE_URL")
        psycopg2 = _load_psycopg2()
        if database_url:
            logging.debug("Connecting to database using DATABASE_URL")
            conn = psycopg2.connect(database_url)
        else:
            logging.info(
                "Connecting to database using config: %s:%s",
                DB_CONFIG["host"],
                DB_CONFIG["port"],
            )
            conn = psycopg2.connect(**DB_CONFIG)
        return conn
    except Exception:
        logger.exception("Database connection error")
        raise
