from aiogram import Dispatcher

from bot.handlers.admin import router as admin_router
from bot.handlers.anime_public import router as anime_public_router
from bot.handlers.common import router as common_router
from bot.handlers.subscription import router as subscription_router


def setup_routers(dispatcher: Dispatcher) -> None:
    dispatcher.include_router(admin_router)
    dispatcher.include_router(subscription_router)
    dispatcher.include_router(anime_public_router)
    dispatcher.include_router(common_router)
