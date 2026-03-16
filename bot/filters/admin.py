from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message
from asyncpg import Pool

from bot.config import Settings
from bot.database import is_user_admin


class AdminOnlyFilter(BaseFilter):
    async def __call__(
        self,
        event: Message | CallbackQuery,
        settings: Settings,
        db_pool: Pool | None = None,
    ) -> bool:
        from_user = event.from_user
        if from_user is None:
            return False

        if from_user.id in settings.admin_ids_set:
            return True

        if db_pool is None:
            return False

        return await is_user_admin(db_pool, from_user.id)
