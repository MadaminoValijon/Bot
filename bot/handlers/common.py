from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.filters.command import CommandObject
from aiogram.types import Message
from asyncpg import Pool

from bot.config import Settings
from bot.database import get_anime_by_code, get_bot_setting, get_episode_by_id, is_user_admin, list_anime_episodes
from bot.keyboards import ANIME_EPISODE_DEEPLINK_PREFIX, user_menu_keyboard

router = Router(name="common")
LEGACY_EPISODE_DEEPLINK_PREFIX = "episode:"
SPONSOR_CHANNEL_SETTING_KEY = "sponsor_channel_username"


def _episode_caption(*, anime_title: str, season_number: int, episode_number: int, show_season: bool, sponsor_channel: str | None) -> str:
    parts = [f"<b>{anime_title}</b>"]
    if show_season:
        parts.append(f"[{season_number}-Fasl] [{episode_number}-Qism]")
    else:
        parts.append(f"[{episode_number}-Qism]")
    if sponsor_channel:
        parts.append(f"Homiy: {sponsor_channel}")
    return "\n".join(parts)


def _season_caption(*, anime_title: str, season_number: int, season_title: str | None) -> str:
    title = (season_title or "").strip()
    if title:
        return f"<b>{anime_title}</b>\n<b>{season_number}-Fasl</b>\n{title}"
    return f"<b>{anime_title}</b>\n<b>{season_number}-Fasl</b>"


@router.message(CommandStart(deep_link=True))
async def cmd_start_deeplink(message: Message, command: CommandObject, db_pool: Pool) -> None:
    deep_link_value = (command.args or "").strip()
    if not deep_link_value:
        await message.answer("Anime kodi topilmadi.")
        return

    if deep_link_value.startswith(ANIME_EPISODE_DEEPLINK_PREFIX) or deep_link_value.startswith(
        LEGACY_EPISODE_DEEPLINK_PREFIX
    ):
        raw_episode_id = deep_link_value
        if raw_episode_id.startswith(ANIME_EPISODE_DEEPLINK_PREFIX):
            raw_episode_id = raw_episode_id.replace(ANIME_EPISODE_DEEPLINK_PREFIX, "", 1)
        else:
            raw_episode_id = raw_episode_id.replace(LEGACY_EPISODE_DEEPLINK_PREFIX, "", 1)
        raw_episode_id = raw_episode_id.strip()
        if not raw_episode_id.isdigit():
            await message.answer("Qism havolasi noto'g'ri.")
            return

        episode = await get_episode_by_id(db_pool, int(raw_episode_id))
        if episode is None:
            await message.answer("Qism topilmadi.")
            return
        all_episodes = await list_anime_episodes(db_pool, int(episode["anime_id"]))
        season_numbers = {int(item["season_number"]) for item in all_episodes}
        show_season = len(season_numbers) > 1
        sponsor_channel = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)

        caption = _episode_caption(
            anime_title=str(episode["anime_title"]),
            season_number=int(episode["season_number"]),
            episode_number=int(episode["episode_number"]),
            show_season=show_season,
            sponsor_channel=sponsor_channel,
        )
        await message.answer_video(video=episode["video_file_id"], caption=caption)
        return

    anime = await get_anime_by_code(db_pool, deep_link_value)
    if anime is None:
        await message.answer("Anime topilmadi.")
        return

    episodes = await list_anime_episodes(db_pool, int(anime["id"]))
    if not episodes:
        await message.answer("Hozircha bu anime uchun qism yuklanmagan.")
        return
    season_numbers = {int(episode["season_number"]) for episode in episodes}
    show_season_in_episode = len(season_numbers) > 1
    sponsor_channel = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)

    anime_intro = f"<b>{anime['title']}</b>\nKod: <code>{str(anime['code']).strip()}</code>"
    try:
        await message.answer_photo(
            photo=anime["poster_file_id"],
            caption=anime_intro,
        )
    except TelegramBadRequest:
        await message.answer(anime_intro)

    current_season: int | None = None
    for episode in episodes:
        season_number = int(episode["season_number"])
        if show_season_in_episode and current_season != season_number:
            current_season = season_number
            season_caption = _season_caption(
                anime_title=str(anime["title"]),
                season_number=season_number,
                season_title=episode["season_title"],
            )
            season_poster = episode["season_poster_file_id"]
            if season_poster:
                try:
                    await message.answer_photo(photo=season_poster, caption=season_caption)
                except TelegramBadRequest:
                    await message.answer(season_caption)
            else:
                await message.answer(season_caption)

        caption = _episode_caption(
            anime_title=str(anime["title"]),
            season_number=season_number,
            episode_number=int(episode["episode_number"]),
            show_season=show_season_in_episode,
            sponsor_channel=sponsor_channel,
        )
        await message.answer_video(video=episode["video_file_id"], caption=caption)


@router.message(CommandStart(deep_link=False))
async def cmd_start(message: Message, settings: Settings, db_pool: Pool) -> None:
    is_admin = False
    if message.from_user is not None:
        is_admin = message.from_user.id in settings.admin_ids_set
        if not is_admin:
            is_admin = await is_user_admin(db_pool, message.from_user.id)

    await message.answer(
        "<b>Salom, anime botga xush kelibsiz.</b>\n"
        "Quyidagi tugmalardan foydalaning.",
        reply_markup=user_menu_keyboard(include_admin_panel=is_admin),
    )


@router.message(Command("admin"))
async def cmd_admin_access_denied(message: Message) -> None:
    await message.answer("Bu panel faqat adminlar uchun.")


@router.message()
async def unsupported_message(message: Message) -> None:
    await message.answer(
        "Kechirasiz, bu xabarni tushunmadim.\n"
    )
