from __future__ import annotations

import random
from collections.abc import Sequence

from asyncpg import Pool, Record, UniqueViolationError

ANIME_CODE_RETRIES = 100
ANIME_CODE_DIGITS = 4


async def upsert_user(pool: Pool, user_id: int, username: str | None, full_name: str | None) -> None:
    await pool.execute(
        """
        INSERT INTO bot_users (user_id, username, full_name, is_blocked, created_at, last_seen_at)
        VALUES ($1, $2, $3, FALSE, NOW(), NOW())
        ON CONFLICT (user_id) DO UPDATE
        SET username = EXCLUDED.username,
            full_name = EXCLUDED.full_name,
            is_blocked = FALSE,
            last_seen_at = NOW();
        """,
        user_id,
        username,
        full_name,
    )


async def mark_user_blocked(pool: Pool, user_id: int, is_blocked: bool) -> None:
    await pool.execute(
        """
        UPDATE bot_users
        SET is_blocked = $2,
            last_seen_at = NOW()
        WHERE user_id = $1;
        """,
        user_id,
        is_blocked,
    )


async def list_user_ids(pool: Pool, exclude_user_id: int | None = None) -> list[int]:
    rows = await pool.fetch(
        """
        SELECT user_id
        FROM bot_users
        WHERE is_blocked = FALSE
          AND ($1::BIGINT IS NULL OR user_id != $1)
        ORDER BY user_id;
        """,
        exclude_user_id,
    )
    return [int(row["user_id"]) for row in rows]


async def add_admin(pool: Pool, user_id: int, added_by: int | None) -> None:
    await pool.execute(
        """
        INSERT INTO bot_users (user_id, username, full_name, created_at, last_seen_at)
        VALUES ($1, NULL, $2, NOW(), NOW())
        ON CONFLICT (user_id) DO NOTHING;
        """,
        user_id,
        f"Admin {user_id}",
    )
    await pool.execute(
        """
        INSERT INTO bot_admins (user_id, added_by, created_at)
        VALUES ($1, $2, NOW())
        ON CONFLICT (user_id) DO NOTHING;
        """,
        user_id,
        added_by,
    )


async def remove_admin(pool: Pool, user_id: int) -> bool:
    result = await pool.execute(
        """
        DELETE FROM bot_admins
        WHERE user_id = $1;
        """,
        user_id,
    )
    return result.endswith("1")


async def is_user_admin(pool: Pool, user_id: int) -> bool:
    value = await pool.fetchval(
        """
        SELECT 1
        FROM bot_admins
        WHERE user_id = $1;
        """,
        user_id,
    )
    return bool(value)


async def get_db_admin_ids(pool: Pool) -> set[int]:
    rows = await pool.fetch("SELECT user_id FROM bot_admins ORDER BY user_id;")
    return {int(row["user_id"]) for row in rows}


async def get_all_admin_ids(pool: Pool, fallback_ids: set[int]) -> set[int]:
    admin_ids = set(fallback_ids)
    admin_ids.update(await get_db_admin_ids(pool))
    return admin_ids


async def get_dashboard_stats(pool: Pool) -> Record:
    return await pool.fetchrow(
        """
        SELECT
            (SELECT COUNT(*)::BIGINT FROM bot_users WHERE is_blocked = FALSE) AS subscribers_total,
            (
                SELECT COUNT(*)::BIGINT
                FROM bot_users
                WHERE is_blocked = FALSE
                  AND created_at >= NOW() - INTERVAL '30 days'
            ) AS subscribers_last_30d,
            (SELECT COUNT(*)::BIGINT FROM animes) AS animes_total,
            ROUND(
                (
                    SELECT COUNT(*)::NUMERIC
                    FROM bot_users
                    WHERE is_blocked = FALSE
                      AND last_seen_at >= NOW() - INTERVAL '30 days'
                ) / 30.0,
                2
            ) AS avg_daily_active_30d;
        """
    )


async def seed_admins(pool: Pool, admin_ids: set[int]) -> None:
    for user_id in admin_ids:
        await add_admin(pool=pool, user_id=user_id, added_by=user_id)


async def _generate_unique_anime_code(pool: Pool) -> str:
    for _ in range(ANIME_CODE_RETRIES):
        code = f"{random.randint(0, (10**ANIME_CODE_DIGITS) - 1):0{ANIME_CODE_DIGITS}d}"
        exists = await pool.fetchval("SELECT 1 FROM animes WHERE code = $1;", code)
        if not exists:
            return code
    raise RuntimeError("Failed to generate unique anime code.")


async def create_anime(
    pool: Pool,
    title: str,
    description: str,
    poster_file_id: str,
    release_channel_chat_id: str,
    created_by: int,
) -> Record:
    for _ in range(ANIME_CODE_RETRIES):
        code = await _generate_unique_anime_code(pool)
        try:
            async with pool.acquire() as connection:
                async with connection.transaction():
                    anime_row = await connection.fetchrow(
                        """
                        INSERT INTO animes (
                            code,
                            title,
                            description,
                            poster_file_id,
                            release_channel_chat_id,
                            created_by,
                            created_at,
                            updated_at
                        )
                        VALUES ($1, $2, $3, $4, $5, $6, NOW(), NOW())
                        RETURNING id, code, title, description, poster_file_id, release_channel_chat_id, created_by, created_at;
                        """,
                        code,
                        title,
                        description,
                        poster_file_id,
                        release_channel_chat_id,
                        created_by,
                    )
                    await connection.execute(
                        """
                        INSERT INTO anime_seasons (
                            anime_id,
                            season_number,
                            title,
                            description,
                            poster_file_id,
                            created_by,
                            created_at
                        )
                        VALUES ($1, 1, $2, $3, $4, $5, NOW());
                        """,
                        anime_row["id"],
                        title,
                        description,
                        poster_file_id,
                        created_by,
                    )
            return anime_row
        except UniqueViolationError:
            continue
    raise RuntimeError("Failed to create anime with unique code.")


async def get_anime_by_code(pool: Pool, code: str) -> Record | None:
    return await pool.fetchrow(
        """
        SELECT id, code, title, description, poster_file_id, release_channel_chat_id, created_by, created_at, updated_at
        FROM animes
        WHERE code = $1;
        """,
        code,
    )


async def search_animes_by_title(pool: Pool, query: str, limit: int = 5) -> list[Record]:
    return await pool.fetch(
        """
        SELECT id, code, title, description, poster_file_id, release_channel_chat_id, created_by, created_at, updated_at
        FROM animes
        WHERE title ILIKE ('%' || $1 || '%')
        ORDER BY title ASC
        LIMIT $2;
        """,
        query,
        limit,
    )


async def get_random_anime(pool: Pool, exclude_code: str | None = None) -> Record | None:
    anime = await pool.fetchrow(
        """
        SELECT id, code, title, description, poster_file_id, release_channel_chat_id, created_by, created_at, updated_at
        FROM animes
        WHERE ($1::TEXT IS NULL OR code <> $1)
        ORDER BY RANDOM()
        LIMIT 1;
        """,
        exclude_code,
    )
    if anime is not None:
        return anime
    if exclude_code is None:
        return None
    return await pool.fetchrow(
        """
        SELECT id, code, title, description, poster_file_id, release_channel_chat_id, created_by, created_at, updated_at
        FROM animes
        ORDER BY RANDOM()
        LIMIT 1;
        """
    )


async def get_anime_by_id(pool: Pool, anime_id: int) -> Record | None:
    return await pool.fetchrow(
        """
        SELECT id, code, title, description, poster_file_id, release_channel_chat_id, created_by, created_at, updated_at
        FROM animes
        WHERE id = $1;
        """,
        anime_id,
    )


async def count_animes(pool: Pool) -> int:
    value = await pool.fetchval("SELECT COUNT(*) FROM animes;")
    if value is None:
        return 0
    return int(value)


async def list_animes_paginated(pool: Pool, limit: int, offset: int) -> list[Record]:
    return await pool.fetch(
        """
        SELECT id, code, title, created_at
        FROM animes
        ORDER BY created_at DESC, id DESC
        LIMIT $1 OFFSET $2;
        """,
        limit,
        offset,
    )


async def add_season(
    pool: Pool,
    anime_id: int,
    title: str,
    description: str,
    poster_file_id: str,
    created_by: int,
) -> Record:
    async with pool.acquire() as connection:
        async with connection.transaction():
            next_number = await connection.fetchval(
                """
                SELECT COALESCE(MAX(season_number), 0) + 1
                FROM anime_seasons
                WHERE anime_id = $1;
                """,
                anime_id,
            )
            season_row = await connection.fetchrow(
                """
                INSERT INTO anime_seasons (
                    anime_id,
                    season_number,
                    title,
                    description,
                    poster_file_id,
                    created_by,
                    created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, NOW())
                RETURNING id, anime_id, season_number, title, description, poster_file_id, created_by, created_at;
                """,
                anime_id,
                next_number,
                title,
                description,
                poster_file_id,
                created_by,
            )
    return season_row


async def get_latest_season(pool: Pool, anime_id: int) -> Record | None:
    return await pool.fetchrow(
        """
        SELECT id, anime_id, season_number, title, description, poster_file_id
        FROM anime_seasons
        WHERE anime_id = $1
        ORDER BY season_number DESC
        LIMIT 1;
        """,
        anime_id,
    )


async def add_episode_to_latest_season(
    pool: Pool,
    anime_id: int,
    video_file_id: str,
    caption: str | None,
    source_message_id: int | None,
    created_by: int,
) -> Record:
    async with pool.acquire() as connection:
        async with connection.transaction():
            # Parallel update-larda episode_number to'qnashuvini oldini oladi.
            await connection.execute("SELECT pg_advisory_xact_lock($1);", anime_id)
            season_row = await connection.fetchrow(
                """
                SELECT id, season_number
                FROM anime_seasons
                WHERE anime_id = $1
                ORDER BY season_number DESC
                LIMIT 1
                FOR UPDATE;
                """,
                anime_id,
            )
            if season_row is None:
                anime_row = await connection.fetchrow(
                    """
                    SELECT title, description, poster_file_id
                    FROM animes
                    WHERE id = $1;
                    """,
                    anime_id,
                )
                season_row = await connection.fetchrow(
                    """
                    INSERT INTO anime_seasons (
                        anime_id, season_number, title, description, poster_file_id, created_by, created_at
                    )
                    VALUES ($1, 1, $2, $3, $4, $5, NOW())
                    RETURNING id, season_number;
                    """,
                    anime_id,
                    anime_row["title"],
                    anime_row["description"],
                    anime_row["poster_file_id"],
                    created_by,
                )

            next_episode_number = await connection.fetchval(
                """
                SELECT COALESCE(MAX(episode_number), 0) + 1
                FROM anime_episodes
                WHERE season_id = $1;
                """,
                season_row["id"],
            )
            episode_row = await connection.fetchrow(
                """
                INSERT INTO anime_episodes (
                    anime_id,
                    season_id,
                    episode_number,
                    video_file_id,
                    caption,
                    source_message_id,
                    created_by,
                    created_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, NOW())
                RETURNING id, anime_id, season_id, episode_number, video_file_id, caption, source_message_id, created_at;
                """,
                anime_id,
                season_row["id"],
                next_episode_number,
                video_file_id,
                caption,
                source_message_id,
                created_by,
            )
            return await connection.fetchrow(
                """
                SELECT e.id,
                       e.anime_id,
                       e.season_id,
                       e.episode_number,
                       e.video_file_id,
                       e.caption,
                       e.source_message_id,
                       e.created_at,
                       s.season_number
                FROM anime_episodes e
                JOIN anime_seasons s ON s.id = e.season_id
                WHERE e.id = $1;
                """,
                episode_row["id"],
            )


async def get_latest_episode(pool: Pool, anime_id: int) -> Record | None:
    return await pool.fetchrow(
        """
        SELECT e.id,
               e.anime_id,
               e.episode_number,
               e.video_file_id,
               s.season_number
        FROM anime_episodes e
        JOIN anime_seasons s ON s.id = e.season_id
        WHERE e.anime_id = $1
        ORDER BY s.season_number DESC, e.episode_number DESC
        LIMIT 1;
        """,
        anime_id,
    )


async def list_anime_episodes(pool: Pool, anime_id: int) -> list[Record]:
    return await pool.fetch(
        """
        SELECT e.id,
               e.anime_id,
               e.episode_number,
               e.video_file_id,
               e.caption,
               e.created_at,
               s.season_number,
               s.title AS season_title,
               s.poster_file_id AS season_poster_file_id
        FROM anime_episodes e
        JOIN anime_seasons s ON s.id = e.season_id
        WHERE e.anime_id = $1
        ORDER BY s.season_number ASC, e.episode_number ASC;
        """,
        anime_id,
    )


async def get_episode_by_id(pool: Pool, episode_id: int) -> Record | None:
    return await pool.fetchrow(
        """
        SELECT e.id,
               e.anime_id,
               e.episode_number,
               e.video_file_id,
               e.caption,
               s.season_number,
               a.title AS anime_title,
               a.code AS anime_code
        FROM anime_episodes e
        JOIN anime_seasons s ON s.id = e.season_id
        JOIN animes a ON a.id = e.anime_id
        WHERE e.id = $1;
        """,
        episode_id,
    )


async def delete_episode(
    pool: Pool,
    anime_id: int,
    season_number: int,
    episode_number: int,
) -> Record | None:
    return await pool.fetchrow(
        """
        DELETE FROM anime_episodes e
        USING anime_seasons s
        WHERE e.season_id = s.id
          AND e.anime_id = $1
          AND s.anime_id = $1
          AND s.season_number = $2
          AND e.episode_number = $3
        RETURNING e.id, e.anime_id, e.season_id, e.episode_number;
        """,
        anime_id,
        season_number,
        episode_number,
    )


async def delete_anime_by_code(pool: Pool, code: str) -> Record | None:
    return await pool.fetchrow(
        """
        DELETE FROM animes
        WHERE code = $1
        RETURNING id, code, title;
        """,
        code,
    )


async def update_anime_field(pool: Pool, anime_id: int, field: str, value: str) -> None:
    field_map = {
        "title": "title",
        "description": "description",
        "poster_file_id": "poster_file_id",
    }
    db_field = field_map.get(field)
    if db_field is None:
        raise ValueError(f"Unsupported anime field: {field}")

    query = f"""
        UPDATE animes
        SET {db_field} = $2,
            updated_at = NOW()
        WHERE id = $1;
    """
    await pool.execute(query, anime_id, value)


async def list_required_channels(pool: Pool, active_only: bool = False) -> list[Record]:
    query = """
        SELECT id,
               chat_id,
               join_url,
               remove_after_subscribers,
               is_active,
               alert_sent,
               created_by,
               created_at,
               updated_at
        FROM required_channels
    """
    if active_only:
        query += " WHERE is_active = TRUE"
    query += " ORDER BY id;"
    return await pool.fetch(query)


async def seed_required_channels(pool: Pool, channels: Sequence[tuple[str, str | None]]) -> None:
    for chat_id, join_url in channels:
        await pool.execute(
            """
            INSERT INTO required_channels (
                chat_id,
                join_url,
                remove_after_subscribers,
                is_active,
                alert_sent,
                created_by,
                created_at,
                updated_at
            )
            VALUES ($1, $2, NULL, TRUE, FALSE, NULL, NOW(), NOW())
            ON CONFLICT (chat_id) DO NOTHING;
            """,
            chat_id,
            join_url,
        )


async def upsert_required_channel(
    pool: Pool,
    chat_id: str,
    join_url: str | None,
    remove_after_subscribers: int | None,
    created_by: int,
) -> Record:
    return await pool.fetchrow(
        """
        INSERT INTO required_channels (
            chat_id,
            join_url,
            remove_after_subscribers,
            is_active,
            alert_sent,
            created_by,
            created_at,
            updated_at
        )
        VALUES ($1, $2, $3, TRUE, FALSE, $4, NOW(), NOW())
        ON CONFLICT (chat_id) DO UPDATE
        SET join_url = EXCLUDED.join_url,
            remove_after_subscribers = EXCLUDED.remove_after_subscribers,
            is_active = TRUE,
            alert_sent = FALSE,
            updated_at = NOW()
        RETURNING id, chat_id, join_url, remove_after_subscribers, is_active, alert_sent;
        """,
        chat_id,
        join_url,
        remove_after_subscribers,
        created_by,
    )


async def deactivate_required_channel(pool: Pool, chat_id: str) -> bool:
    result = await pool.execute(
        """
        UPDATE required_channels
        SET is_active = FALSE,
            updated_at = NOW()
        WHERE chat_id = $1
          AND is_active = TRUE;
        """,
        chat_id,
    )
    return result.endswith("1")


async def deactivate_required_channel_by_id(pool: Pool, channel_id: int, alert_sent: bool) -> None:
    await pool.execute(
        """
        UPDATE required_channels
        SET is_active = FALSE,
            alert_sent = $2,
            updated_at = NOW()
        WHERE id = $1;
        """,
        channel_id,
        alert_sent,
    )


async def get_bot_setting(pool: Pool, key: str) -> str | None:
    return await pool.fetchval(
        """
        SELECT value
        FROM bot_settings
        WHERE key = $1;
        """,
        key,
    )


async def set_bot_setting(pool: Pool, key: str, value: str) -> None:
    await pool.execute(
        """
        INSERT INTO bot_settings (key, value, updated_at)
        VALUES ($1, $2, NOW())
        ON CONFLICT (key) DO UPDATE
        SET value = EXCLUDED.value,
            updated_at = NOW();
        """,
        key,
        value,
    )
