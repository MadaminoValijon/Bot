from asyncpg import Pool

SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS bot_users (
        user_id BIGINT PRIMARY KEY,
        username TEXT,
        full_name TEXT,
        is_blocked BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS bot_admins (
        user_id BIGINT PRIMARY KEY REFERENCES bot_users(user_id) ON DELETE CASCADE,
        added_by BIGINT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS animes (
        id BIGSERIAL PRIMARY KEY,
        code CHAR(4) UNIQUE NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        poster_file_id TEXT NOT NULL,
        release_channel_chat_id TEXT,
        created_by BIGINT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    ALTER TABLE animes
    ADD COLUMN IF NOT EXISTS release_channel_chat_id TEXT;
    """,
    """
    CREATE TABLE IF NOT EXISTS anime_seasons (
        id BIGSERIAL PRIMARY KEY,
        anime_id BIGINT NOT NULL REFERENCES animes(id) ON DELETE CASCADE,
        season_number INTEGER NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        poster_file_id TEXT NOT NULL,
        created_by BIGINT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (anime_id, season_number)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS anime_episodes (
        id BIGSERIAL PRIMARY KEY,
        anime_id BIGINT NOT NULL REFERENCES animes(id) ON DELETE CASCADE,
        season_id BIGINT NOT NULL REFERENCES anime_seasons(id) ON DELETE CASCADE,
        episode_number INTEGER NOT NULL,
        video_file_id TEXT NOT NULL,
        caption TEXT,
        source_message_id BIGINT,
        created_by BIGINT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (season_id, episode_number)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS required_channels (
        id BIGSERIAL PRIMARY KEY,
        chat_id TEXT UNIQUE NOT NULL,
        join_url TEXT,
        remove_after_subscribers INTEGER,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        alert_sent BOOLEAN NOT NULL DEFAULT FALSE,
        created_by BIGINT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS bot_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
)


async def initialize_schema(pool: Pool) -> None:
    async with pool.acquire() as connection:
        async with connection.transaction():
            for statement in SCHEMA_STATEMENTS:
                await connection.execute(statement)
