from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery
from asyncpg import Pool

from bot.config import Settings
from bot.keyboards import CHECK_SUBSCRIPTION_CALLBACK, subscription_keyboard
from bot.services import get_effective_required_channels, get_missing_subscriptions

router = Router(name="subscription")


def _missing_text(channels_count: int) -> str:
    if channels_count <= 1:
        return "Davom etish uchun 1 ta majburiy kanalga obuna bo'ling."
    return f"Davom etish uchun {channels_count} ta majburiy kanalga obuna bo'ling."


async def _show_missing_channels(callback_query: CallbackQuery, missing_channels) -> None:
    if callback_query.message is None:
        return

    text = _missing_text(len(missing_channels))
    markup = subscription_keyboard(missing_channels)
    try:
        await callback_query.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await callback_query.message.answer(text, reply_markup=markup)


@router.callback_query(F.data == CHECK_SUBSCRIPTION_CALLBACK)
async def check_subscription_status(
    callback_query: CallbackQuery,
    settings: Settings,
    bot: Bot,
    db_pool: Pool,
) -> None:
    if callback_query.from_user is None:
        await callback_query.answer("Foydalanuvchi topilmadi.", show_alert=True)
        return

    required_channels = await get_effective_required_channels(
        db_pool=db_pool,
        fallback_channels=settings.required_channels,
    )
    missing_channels = await get_missing_subscriptions(
        bot=bot,
        user_id=callback_query.from_user.id,
        required_channels=required_channels,
    )

    if missing_channels:
        await callback_query.answer("Obuna to'liq emas.", show_alert=True)
        await _show_missing_channels(callback_query, missing_channels)
        return

    success_text = "Obuna tasdiqlandi. Endi botdan foydalanishingiz mumkin."
    if callback_query.message is not None:
        try:
            await callback_query.message.edit_text(success_text)
        except TelegramBadRequest:
            await callback_query.message.answer(success_text)
    await callback_query.answer("Obuna tasdiqlandi.", show_alert=True)
