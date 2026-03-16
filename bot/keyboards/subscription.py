from collections.abc import Sequence

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import RequiredChannel

CHECK_SUBSCRIPTION_CALLBACK = "check_subscription_status"


def _channel_join_url(channel: RequiredChannel) -> str | None:
    if channel.join_url:
        return channel.join_url
    if channel.chat_id.startswith("@"):
        return f"https://t.me/{channel.chat_id[1:]}"
    return None


def subscription_keyboard(channels: Sequence[RequiredChannel]) -> InlineKeyboardMarkup:
    keyboard: list[list[InlineKeyboardButton]] = []
    index = 1
    for channel in channels:
        join_url = _channel_join_url(channel)
        if join_url is None:
            continue

        label = f"{index}-kanal"
        if channel.chat_id.startswith("@"):
            label = f"{label} ({channel.chat_id})"
        keyboard.append([InlineKeyboardButton(text=label, url=join_url)])
        index += 1

    keyboard.append(
        [
            InlineKeyboardButton(
                text="Obunani tekshirish",
                callback_data=CHECK_SUBSCRIPTION_CALLBACK,
            )
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=keyboard)
