from collections.abc import Awaitable, Callable
import time
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message
from asyncpg import Pool

from bot.config import Settings
from bot.database import is_user_admin
from bot.keyboards import CHECK_SUBSCRIPTION_CALLBACK, subscription_keyboard
from bot.services import (
    get_effective_required_channels,
    get_missing_subscriptions,
    process_channel_limits,
)


def _missing_text(channels_count: int) -> str:
    if channels_count <= 1:
        return "Davom etish uchun 1 ta majburiy kanalga obuna bo'ling."
    return f"Davom etish uchun {channels_count} ta majburiy kanalga obuna bo'ling."


class SubscriptionRequiredMiddleware(BaseMiddleware):
    def __init__(self) -> None:
        super().__init__()
        self._last_limit_check_monotonic = 0.0

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: dict[str, Any],
    ) -> Any:
        settings: Settings | None = data.get("settings")
        bot: Bot | None = data.get("bot")
        db_pool: Pool | None = data.get("db_pool")
        if settings is None or bot is None:
            return await handler(event, data)

        required_channels = await get_effective_required_channels(
            db_pool=db_pool,
            fallback_channels=settings.required_channels,
        )
        if not required_channels:
            return await handler(event, data)

        now = time.monotonic()
        if now - self._last_limit_check_monotonic >= 120:
            self._last_limit_check_monotonic = now
            await process_channel_limits(
                bot=bot,
                db_pool=db_pool,
                fallback_admin_ids=settings.admin_ids_set,
            )

        user_id: int | None = None
        is_private_chat = False

        if isinstance(event, Message):
            if event.from_user is not None:
                user_id = event.from_user.id
            is_private_chat = event.chat.type == ChatType.PRIVATE
        else:
            if event.from_user is not None:
                user_id = event.from_user.id
            is_private_chat = event.message is not None and event.message.chat.type == ChatType.PRIVATE
            if event.data == CHECK_SUBSCRIPTION_CALLBACK:
                return await handler(event, data)

        is_admin = False
        if user_id is not None:
            is_admin = user_id in settings.admin_ids_set
            if not is_admin and db_pool is not None:
                is_admin = await is_user_admin(db_pool, user_id)

        if user_id is None or not is_private_chat or is_admin:
            return await handler(event, data)

        missing_channels = await get_missing_subscriptions(
            bot=bot,
            user_id=user_id,
            required_channels=required_channels,
        )
        if not missing_channels:
            return await handler(event, data)

        text = _missing_text(len(missing_channels))
        markup = subscription_keyboard(missing_channels)

        if isinstance(event, Message):
            await event.answer(text, reply_markup=markup)
        else:
            await event.answer("Avval majburiy kanallarga obuna bo'ling.", show_alert=True)
            if event.message is not None:
                await event.message.answer(text, reply_markup=markup)
        return None
