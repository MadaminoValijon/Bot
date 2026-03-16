import logging
from dataclasses import dataclass
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from asyncpg import Pool

from bot.config import RequiredChannel
from bot.database import (
    deactivate_required_channel_by_id,
    get_all_admin_ids,
    list_required_channels,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EffectiveChannel:
    id: int | None
    chat_id: str
    join_url: str | None
    remove_after_subscribers: int | None
    alert_sent: bool
    source: str


def _build_join_url(chat_id: str, join_url: str | None) -> str | None:
    if join_url:
        return join_url
    if chat_id.startswith("@"):
        return f"https://t.me/{chat_id[1:]}"
    return None


def _from_db_row(row: Any) -> EffectiveChannel:
    return EffectiveChannel(
        id=int(row["id"]),
        chat_id=str(row["chat_id"]),
        join_url=_build_join_url(str(row["chat_id"]), row["join_url"]),
        remove_after_subscribers=row["remove_after_subscribers"],
        alert_sent=bool(row["alert_sent"]),
        source="db",
    )


def _from_settings(channel: RequiredChannel) -> EffectiveChannel:
    return EffectiveChannel(
        id=None,
        chat_id=channel.chat_id,
        join_url=_build_join_url(channel.chat_id, channel.join_url),
        remove_after_subscribers=None,
        alert_sent=False,
        source="env",
    )


async def get_effective_required_channels(
    db_pool: Pool | None,
    fallback_channels: tuple[RequiredChannel, ...],
) -> list[EffectiveChannel]:
    if db_pool is not None:
        rows = await list_required_channels(db_pool, active_only=True)
        if rows:
            return [_from_db_row(row) for row in rows]

    return [_from_settings(channel) for channel in fallback_channels]


async def get_channels_with_subscribers(
    bot: Bot,
    channels: list[EffectiveChannel],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for channel in channels:
        subscribers: int | None = None
        error: str | None = None
        try:
            subscribers = await bot.get_chat_member_count(channel.chat_id)
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            error = str(exc)

        result.append(
            {
                "id": channel.id,
                "chat_id": channel.chat_id,
                "join_url": channel.join_url,
                "remove_after_subscribers": channel.remove_after_subscribers,
                "alert_sent": channel.alert_sent,
                "source": channel.source,
                "subscribers": subscribers,
                "error": error,
            }
        )
    return result


async def process_channel_limits(
    bot: Bot,
    db_pool: Pool | None,
    fallback_admin_ids: set[int],
) -> None:
    if db_pool is None:
        return

    channels = await get_effective_required_channels(db_pool=db_pool, fallback_channels=())
    if not channels:
        return

    admin_ids = await get_all_admin_ids(db_pool, fallback_admin_ids)
    for channel in channels:
        if channel.id is None:
            continue
        if channel.remove_after_subscribers is None or channel.remove_after_subscribers <= 0:
            continue
        if channel.alert_sent:
            continue

        try:
            subscribers = await bot.get_chat_member_count(channel.chat_id)
        except (TelegramBadRequest, TelegramForbiddenError):
            continue

        if subscribers < channel.remove_after_subscribers:
            continue

        await deactivate_required_channel_by_id(
            pool=db_pool,
            channel_id=channel.id,
            alert_sent=True,
        )
        text = (
            "Kanal limitga yetdi va majburiy obunadan o'chirildi.\n"
            f"Kanal: {channel.chat_id}\n"
            f"Obunachilar: {subscribers}\n"
            f"Limit: {channel.remove_after_subscribers}"
        )
        for admin_id in admin_ids:
            try:
                await bot.send_message(admin_id, text)
            except (TelegramBadRequest, TelegramForbiddenError):
                logger.warning("Failed to notify admin %s about channel limit", admin_id)
