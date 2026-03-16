from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message
from asyncpg import Pool

from bot.database import upsert_user


class UserActivityMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: dict[str, Any],
    ) -> Any:
        db_pool: Pool | None = data.get("db_pool")
        if db_pool is not None:
            if isinstance(event, Message):
                if event.chat.type == ChatType.PRIVATE and event.from_user is not None:
                    await upsert_user(
                        pool=db_pool,
                        user_id=event.from_user.id,
                        username=event.from_user.username,
                        full_name=event.from_user.full_name,
                    )
            else:
                if event.message is not None and event.message.chat.type == ChatType.PRIVATE:
                    if event.from_user is not None:
                        await upsert_user(
                            pool=db_pool,
                            user_id=event.from_user.id,
                            username=event.from_user.username,
                            full_name=event.from_user.full_name,
                        )
        return await handler(event, data)
