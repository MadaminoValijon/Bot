import logging
from collections.abc import Sequence
from typing import Protocol

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot.config import RequiredChannel

logger = logging.getLogger(__name__)


class ChannelLike(Protocol):
    chat_id: str
    join_url: str | None


async def _resolve_channel_identity(bot: Bot, channel: ChannelLike) -> tuple[str, str | None]:
    display_chat_id = channel.chat_id
    join_url = channel.join_url

    try:
        chat = await bot.get_chat(channel.chat_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        chat = None

    if chat is not None:
        username = getattr(chat, "username", None)
        if username:
            display_chat_id = f"@{username}"
            if not join_url:
                join_url = f"https://t.me/{username}"

    return display_chat_id, join_url


async def get_missing_subscriptions(
    bot: Bot,
    user_id: int,
    required_channels: Sequence[ChannelLike],
) -> list[RequiredChannel]:
    missing_channels: list[RequiredChannel] = []
    for channel in required_channels:
        try:
            member = await bot.get_chat_member(chat_id=channel.chat_id, user_id=user_id)
        except (TelegramBadRequest, TelegramForbiddenError):
            logger.warning("Skipping invalid or inaccessible required channel: %s", channel.chat_id)
            continue

        if member.status in {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED}:
            display_chat_id, join_url = await _resolve_channel_identity(bot, channel)
            missing_channels.append(RequiredChannel(chat_id=display_chat_id, join_url=join_url))

    return missing_channels
