import logging

import asyncpg
from asyncpg import Pool

logger = logging.getLogger(__name__)


async def create_pg_pool(dsn: str, min_size: int = 1, max_size: int = 10) -> Pool:
    pool = await asyncpg.create_pool(
        dsn=dsn,
        min_size=min_size,
        max_size=max_size,
        command_timeout=60,
    )

    async with pool.acquire() as connection:
        await connection.execute("SELECT 1;")

    logger.info("PostgreSQL pool is ready")
    return pool


async def close_pg_pool(pool: Pool | None) -> None:
    if pool is None or pool.is_closing():
        return

    await pool.close()
    logger.info("PostgreSQL pool closed")
