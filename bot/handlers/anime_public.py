from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InputMediaPhoto, Message
from asyncpg import Pool, Record

from bot.database import (
    count_animes,
    get_anime_by_code,
    get_anime_by_id,
    get_bot_setting,
    get_random_anime,
    list_anime_episodes,
    list_animes_paginated,
    search_animes_by_title,
)
from bot.keyboards import (
    ANIME_EPISODES_CALLBACK_PREFIX,
    ANIME_LIST_ITEM_PREFIX,
    ANIME_LIST_NOOP,
    ANIME_LIST_PAGE_PREFIX,
    ANIME_RANDOM_CALLBACK_PREFIX,
    BTN_BARCHA_ANIMELAR,
    BTN_ANIME_QIDIRISH,
    BTN_RANDOM_ANIME,
    anime_list_public_keyboard,
    anime_episodes_keyboard,
)
from bot.states import PublicStates

router = Router(name="anime_public")
ANIME_LIST_PAGE_SIZE = 10
SPONSOR_CHANNEL_SETTING_KEY = "sponsor_channel_username"
PUBLIC_MENU_BUTTONS = {BTN_ANIME_QIDIRISH, BTN_RANDOM_ANIME, BTN_BARCHA_ANIMELAR}


@router.message(StateFilter("*"), F.text.in_(PUBLIC_MENU_BUTTONS))
async def public_buttons_skip_state(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current is None:
        raise SkipHandler()
    await state.clear()
    raise SkipHandler()


def _anime_caption(anime: Record) -> str:
    anime_code = str(anime["code"]).strip()
    return f"<b>{anime['title']}</b>\n\n{anime['description']}\n\nKod: <code>{anime_code}</code>"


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


async def _send_anime_card(message: Message, anime: Record, include_random_button: bool) -> None:
    anime_code = str(anime["code"]).strip()
    caption = _anime_caption(anime)
    markup = anime_episodes_keyboard(
        anime_code,
        include_random_button=include_random_button,
    )
    try:
        await message.answer_photo(
            photo=anime["poster_file_id"],
            caption=caption,
            reply_markup=markup,
        )
    except TelegramBadRequest:
        # Some legacy rows may contain invalid/expired file_id values.
        await message.answer(caption, reply_markup=markup)


async def _edit_or_send_anime_card_from_callback(
    callback_query: CallbackQuery,
    anime: Record,
    *,
    include_random_button: bool,
) -> None:
    if callback_query.message is None:
        return

    anime_code = str(anime["code"]).strip()
    caption = _anime_caption(anime)
    markup = anime_episodes_keyboard(
        anime_code,
        include_random_button=include_random_button,
    )
    message = callback_query.message

    try:
        await message.edit_media(
            media=InputMediaPhoto(
                media=anime["poster_file_id"],
                caption=caption,
            ),
            reply_markup=markup,
        )
        return
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return

    try:
        await message.edit_text(caption, reply_markup=markup)
        return
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return

    try:
        await message.answer_photo(
            photo=anime["poster_file_id"],
            caption=caption,
            reply_markup=markup,
        )
    except TelegramBadRequest:
        await message.answer(caption, reply_markup=markup)


async def _build_public_anime_list_page(
    db_pool: Pool,
    *,
    requested_page: int,
) -> tuple[str, InlineKeyboardMarkup | None]:
    total = await count_animes(db_pool)
    if total <= 0:
        return "Hozircha bazada anime yo'q.", None

    total_pages = (total + ANIME_LIST_PAGE_SIZE - 1) // ANIME_LIST_PAGE_SIZE
    page = max(1, min(requested_page, total_pages))
    offset = (page - 1) * ANIME_LIST_PAGE_SIZE
    rows = await list_animes_paginated(
        pool=db_pool,
        limit=ANIME_LIST_PAGE_SIZE,
        offset=offset,
    )
    items = [
        {
            "id": int(row["id"]),
            "title": str(row["title"]),
            "code": str(row["code"]).strip(),
        }
        for row in rows
    ]
    text = (
        "<b>Barcha animelar</b>\n"
        f"Sahifa: {page}/{total_pages}\n"
        f"Jami anime: {total}\n"
        "Tanlang:"
    )
    return text, anime_list_public_keyboard(items, page=page, total_pages=total_pages)


@router.message(F.text == BTN_ANIME_QIDIRISH)
async def anime_search_start(message: Message, state: FSMContext) -> None:
    await state.set_state(PublicStates.anime_search_query)
    await message.answer("Anime nomini yuboring.")


@router.message(PublicStates.anime_search_query)
async def anime_search_query(message: Message, state: FSMContext, db_pool: Pool) -> None:
    query = (message.text or "").strip()
    if not query:
        await message.answer("So'rov bo'sh bo'lmasin. Nom yoki kod yuboring.")
        return

    if query == BTN_ANIME_QIDIRISH:
        await message.answer("Anime nomi yoki 4 xonali kodini yuboring.")
        return

    if query == BTN_RANDOM_ANIME:
        anime = await get_random_anime(db_pool)
        if anime is None:
            await message.answer("Hozircha bazada anime yo'q.")
            return
        await state.clear()
        await _send_anime_card(message, anime, include_random_button=True)
        return

    if query == BTN_BARCHA_ANIMELAR:
        await state.clear()
        text, markup = await _build_public_anime_list_page(db_pool, requested_page=1)
        await message.answer(text, reply_markup=markup)
        return

    if query.lower() in {"/cancel", "cancel"}:
        await state.clear()
        await message.answer("Qidiruv bekor qilindi.")
        return

    anime: Record | None = None
    if query.isdigit() and len(query) in {4, 6}:
        anime = await get_anime_by_code(db_pool, query)
    else:
        matches = await search_animes_by_title(db_pool, query, limit=5)
        if not matches:
            await message.answer("Hech narsa topilmadi. Boshqa nom kiriting.")
            return
        if len(matches) > 1:
            lines = ["Bir nechta anime topildi. Kodini yuboring:"]
            for item in matches:
                lines.append(f"- {item['title']} | <code>{str(item['code']).strip()}</code>")
            await message.answer("\n".join(lines))
            return
        anime = matches[0]

    if anime is None:
        await message.answer("Anime topilmadi. Qayta urinib ko'ring.")
        return

    await state.clear()
    await _send_anime_card(message, anime, include_random_button=True)


@router.message(F.text == BTN_RANDOM_ANIME)
async def show_random_anime(message: Message, state: FSMContext, db_pool: Pool) -> None:
    anime = await get_random_anime(db_pool)
    if anime is None:
        await message.answer("Hozircha bazada anime yo'q.")
        return

    await state.clear()
    await _send_anime_card(message, anime, include_random_button=True)


@router.message(F.text == BTN_BARCHA_ANIMELAR)
async def show_all_animes(message: Message, state: FSMContext, db_pool: Pool) -> None:
    await state.clear()
    text, markup = await _build_public_anime_list_page(db_pool, requested_page=1)
    await message.answer(text, reply_markup=markup)


@router.message(F.text.regexp(r"^\d{4,6}$"))
async def show_anime_by_code(message: Message, db_pool: Pool) -> None:
    anime = await get_anime_by_code(db_pool, message.text.strip())
    if anime is None:
        await message.answer("Bunday anime kodi topilmadi.")
        return

    await _send_anime_card(
        message,
        anime,
        include_random_button=message.chat.type == ChatType.PRIVATE,
    )


@router.callback_query(F.data.startswith(ANIME_RANDOM_CALLBACK_PREFIX))
async def random_anime_callback(callback_query: CallbackQuery, db_pool: Pool) -> None:
    if callback_query.data is None:
        return
    if callback_query.message is None or callback_query.message.chat.type != ChatType.PRIVATE:
        await callback_query.answer("Random faqat shaxsiy chatda ishlaydi.", show_alert=True)
        return

    exclude_code = callback_query.data.replace(ANIME_RANDOM_CALLBACK_PREFIX, "", 1).strip() or None
    anime = await get_random_anime(db_pool, exclude_code=exclude_code)
    if anime is None:
        await callback_query.answer("Hozircha bazada anime yo'q.", show_alert=True)
        return

    await _edit_or_send_anime_card_from_callback(
        callback_query,
        anime,
        include_random_button=True,
    )

    await callback_query.answer("Random anime yangilandi.")


@router.callback_query(F.data == ANIME_LIST_NOOP)
async def anime_list_noop(callback_query: CallbackQuery) -> None:
    await callback_query.answer()


@router.callback_query(F.data.startswith(ANIME_LIST_PAGE_PREFIX))
async def anime_list_change_page(callback_query: CallbackQuery, db_pool: Pool) -> None:
    if callback_query.data is None:
        return
    raw_page = callback_query.data.replace(ANIME_LIST_PAGE_PREFIX, "", 1).strip()
    if not raw_page.isdigit():
        await callback_query.answer("Sahifa formati noto'g'ri.", show_alert=True)
        return

    text, markup = await _build_public_anime_list_page(db_pool, requested_page=int(raw_page))
    await callback_query.answer()
    if callback_query.message is None:
        return
    try:
        await callback_query.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await callback_query.message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith(ANIME_LIST_ITEM_PREFIX))
async def anime_list_item_click(callback_query: CallbackQuery, db_pool: Pool) -> None:
    if callback_query.data is None:
        return
    raw_anime_id = callback_query.data.replace(ANIME_LIST_ITEM_PREFIX, "", 1).strip()
    if not raw_anime_id.isdigit():
        await callback_query.answer("Anime ID noto'g'ri.", show_alert=True)
        return

    anime = await get_anime_by_id(db_pool, int(raw_anime_id))
    if anime is None:
        await callback_query.answer("Anime topilmadi.", show_alert=True)
        return
    include_random = (
        callback_query.message is not None and callback_query.message.chat.type == ChatType.PRIVATE
    )
    await _edit_or_send_anime_card_from_callback(
        callback_query,
        anime,
        include_random_button=include_random,
    )
    await callback_query.answer("Anime ochildi.")




@router.callback_query(F.data.startswith(ANIME_EPISODES_CALLBACK_PREFIX))
async def send_anime_episodes(
    callback_query: CallbackQuery,
    db_pool: Pool,
    bot: Bot,
) -> None:
    if callback_query.data is None:
        return
    anime_code = callback_query.data.replace(ANIME_EPISODES_CALLBACK_PREFIX, "", 1)
    anime = await get_anime_by_code(db_pool, anime_code)
    if anime is None:
        await callback_query.answer("Anime topilmadi.", show_alert=True)
        return

    episodes = await list_anime_episodes(db_pool, int(anime["id"]))
    if not episodes:
        await callback_query.answer("Hozircha qism yuklanmagan.", show_alert=True)
        return
    season_numbers = {int(episode["season_number"]) for episode in episodes}
    show_season_in_episode = len(season_numbers) > 1
    sponsor_channel = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)

    target_chat_id: int
    if callback_query.message is not None and callback_query.message.chat.type == ChatType.PRIVATE:
        target_chat_id = callback_query.message.chat.id
    else:
        if callback_query.from_user is None:
            return
        target_chat_id = callback_query.from_user.id

    try:
        current_season: int | None = None
        for episode in episodes:
            season_number = int(episode["season_number"])
            if show_season_in_episode and current_season != season_number:
                current_season = season_number
                season_poster = episode["season_poster_file_id"]
                season_caption = _season_caption(
                    anime_title=str(anime["title"]),
                    season_number=season_number,
                    season_title=episode["season_title"],
                )
                if season_poster:
                    await bot.send_photo(
                        chat_id=target_chat_id,
                        photo=season_poster,
                        caption=season_caption,
                    )
                else:
                    await bot.send_message(chat_id=target_chat_id, text=season_caption)

            caption = _episode_caption(
                anime_title=str(anime["title"]),
                season_number=season_number,
                episode_number=int(episode["episode_number"]),
                show_season=show_season_in_episode,
                sponsor_channel=sponsor_channel,
            )
            await bot.send_video(
                chat_id=target_chat_id,
                video=episode["video_file_id"],
                caption=caption,
            )
    except (TelegramBadRequest, TelegramForbiddenError):
        await callback_query.answer(
            "Qismlarni yuborib bo'lmadi. Botga /start yozib qayta urinib ko'ring.",
            show_alert=True,
        )
        return

    await callback_query.answer("Qismlar yuborildi.",)
