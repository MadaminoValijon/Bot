import asyncio
import logging
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from asyncpg import Pool

from bot.config import Settings, get_settings
from bot.database import (
    close_pg_pool,
    create_pg_pool,
    initialize_schema,
    seed_admins,
    seed_required_channels,
)
from bot.handlers import setup_routers
from bot.logging_config import configure_logging
from bot.middlewares import SubscriptionRequiredMiddleware, UserActivityMiddleware

logger = logging.getLogger(__name__)


async def on_startup(bot: Bot, settings: Settings, db_pool: Pool) -> None:
    await initialize_schema(db_pool)
    await seed_admins(db_pool, settings.admin_ids_set)
    await seed_required_channels(
        db_pool,
        [(channel.chat_id, channel.join_url) for channel in settings.required_channels],
    )

    me = await bot.get_me()
    logger.info("Bot started: @%s", me.username)
    logger.info("Using database: %s", settings.postgres_db)
    logger.info("DB pool opened: %s", not db_pool.is_closing())


def _build_default_properties(settings: Settings) -> DefaultBotProperties:
    mode = settings.bot_parse_mode.upper()
    try:
        parse_mode = ParseMode(mode)
    except ValueError:
        logger.warning("Unknown BOT_PARSE_MODE=%s, fallback to HTML", settings.bot_parse_mode)
        parse_mode = ParseMode.HTML

    return DefaultBotProperties(parse_mode=parse_mode)


async def run_bot() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    db_pool: Pool | None = None
    bot: Bot | None = None

    try:
        db_pool = await create_pg_pool(
            dsn=settings.build_postgres_dsn(),
            min_size=settings.postgres_min_pool_size,
            max_size=settings.postgres_max_pool_size,
        )

        bot = Bot(
            token=settings.bot_token.get_secret_value(),
            default=_build_default_properties(settings),
        )

        dispatcher = Dispatcher()
        user_activity_middleware = UserActivityMiddleware()
        subscription_middleware = SubscriptionRequiredMiddleware()
        dispatcher.message.outer_middleware(user_activity_middleware)
        dispatcher.callback_query.outer_middleware(user_activity_middleware)
        dispatcher.message.outer_middleware(subscription_middleware)
        dispatcher.callback_query.outer_middleware(subscription_middleware)
        setup_routers(dispatcher)
        dispatcher.startup.register(on_startup)

        try:
            await dispatcher.start_polling(
                bot,
                allowed_updates=dispatcher.resolve_used_update_types(),
                settings=settings,
                db_pool=db_pool,
            )
        except TelegramUnauthorizedError:
            logger.error(
                "Telegram authorization failed. Check BOT_TOKEN in .env. "
                "The token can be revoked, outdated, or from another bot."
            )
            raise SystemExit(1)
    finally:
        await close_pg_pool(db_pool)
        if bot is not None:
            await bot.session.close()
        logger.info("Bot shutdown complete")


def main() -> None:
    with suppress(KeyboardInterrupt):
        asyncio.run(run_bot())
