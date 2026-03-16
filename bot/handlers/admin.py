import asyncio
import re
# tomosha qilish
from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, MessageOriginChannel
from asyncpg import Pool

from bot.config import Settings
from bot.database import (
    add_admin,
    add_episode_to_latest_season,
    add_season,
    count_animes,
    create_anime,
    delete_anime_by_code,
    delete_episode,
    deactivate_required_channel,
    get_all_admin_ids,
    get_anime_by_code,
    get_anime_by_id,
    get_bot_setting,
    get_dashboard_stats,
    get_latest_episode,
    list_animes_paginated,
    list_user_ids,
    mark_user_blocked,
    remove_admin,
    set_bot_setting,
    update_anime_field,
    upsert_required_channel,
)
from bot.filters import AdminOnlyFilter
from bot.keyboards import (
    ADMIN_MENU_BUTTONS,
    CB_ADMINS_ADD,
    CB_ADMINS_LIST,
    CB_ADMINS_REMOVE,
    CB_ANIME_ADD,
    CB_DELETE_ANIME_FULL,
    CB_DELETE_EPISODE,
    CB_ANIME_EDIT,
    CB_ANIME_EDIT_FIELD_DESCRIPTION,
    CB_ANIME_EDIT_FIELD_POSTER,
    CB_ANIME_EDIT_FIELD_TITLE,
    CB_ANIME_LIST_ITEM_PREFIX,
    CB_ANIME_LIST_NOOP,
    CB_ANIME_LIST_PAGE_PREFIX,
    CB_CHANNELS_ADD,
    CB_CHANNELS_REFRESH,
    CB_CHANNELS_REMOVE,
    CB_EPISODE_ADD,
    CB_POST_BACK,
    CB_POST_FULL,
    CB_POST_ONGOING,
    CB_SEASON_ADD,
    BTN_ADMIN_PANEL,
    BTN_BARCHA_ANIMELAR,
    BTN_ANIME_QIDIRISH,
    BTN_RANDOM_ANIME,
    admin_menu_keyboard,
    admins_manage_keyboard,
    anime_delete_keyboard,
    anime_edit_field_keyboard,
    anime_list_keyboard,
    anime_episodes_keyboard,
    episode_watch_keyboard,
    anime_manage_keyboard,
    channels_manage_keyboard,
    post_prepare_keyboard,
    user_menu_keyboard,
)
from bot.keyboards.admin import (
    BTN_ADMINLAR,
    BTN_BARCHA_ANIMELAR,
    BTN_ANIME_OCHIRISH,
    BTN_ANIMELAR_SOZLASH,
    BTN_HOMIY_KANAL,
    BTN_KANALLAR,
    BTN_ORQAGA,
    BTN_POST_TAYYORLASH,
    BTN_STATISTIKA,
    BTN_XABAR_YUBORISH,
)
from bot.services import get_channels_with_subscribers, get_effective_required_channels
from bot.states import AdminStates

router = Router(name="admin")
router.message.filter(AdminOnlyFilter())
router.callback_query.filter(AdminOnlyFilter())

SPONSOR_CHANNEL_SETTING_KEY = "sponsor_channel_username"
ANIME_LIST_PAGE_SIZE = 10
EPISODE_COLLECT_LOCKS: dict[tuple[int, int], asyncio.Lock] = {}
STATE_ESCAPE_BUTTONS = ADMIN_MENU_BUTTONS | {
    BTN_ADMIN_PANEL,
    BTN_ORQAGA,
    BTN_ANIME_QIDIRISH,
    BTN_RANDOM_ANIME,
    BTN_BARCHA_ANIMELAR,
}


def _normalize_code(raw: str) -> str:
    return raw.strip()


def _normalize_channel_username(raw: str) -> str | None:
    value = raw.strip()
    if not re.fullmatch(r"@[A-Za-z0-9_]{4,32}", value):
        return None
    return value


def _normalize_channel_reference(raw: str) -> str | None:
    value = raw.strip()
    if re.fullmatch(r"@[A-Za-z0-9_]{4,32}", value):
        return value
    if re.fullmatch(r"-100\d{6,}", value):
        return value
    return None


def _parse_season_episode(raw: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"\s*(\d+)\s*[-:/]\s*(\d+)\s*", raw)
    if match is None:
        return None

    season_number = int(match.group(1))
    episode_number = int(match.group(2))
    if season_number <= 0 or episode_number <= 0:
        return None
    return season_number, episode_number


def _extract_episode_video_file_id(message: Message) -> str | None:
    if message.video is not None:
        return message.video.file_id
    if message.document is not None:
        mime_type = message.document.mime_type or ""
        if mime_type.startswith("video/"):
            return message.document.file_id
    return None


def _resolve_broadcast_source(message: Message) -> tuple[int, int]:
    if isinstance(message.forward_origin, MessageOriginChannel):
        return message.forward_origin.chat.id, message.forward_origin.message_id
    if message.forward_from_chat is not None and message.forward_from_message_id is not None:
        return message.forward_from_chat.id, message.forward_from_message_id
    return message.chat.id, message.message_id


def _resolve_episode_source_message_id(message: Message) -> int:
    if isinstance(message.forward_origin, MessageOriginChannel):
        return message.forward_origin.message_id
    if message.forward_from_message_id is not None:
        return message.forward_from_message_id
    return message.message_id


def _get_episode_collect_lock(message: Message) -> asyncio.Lock:
    chat_id = message.chat.id if message.chat is not None else 0
    user_id = message.from_user.id if message.from_user is not None else 0
    key = (chat_id, user_id)
    lock = EPISODE_COLLECT_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        EPISODE_COLLECT_LOCKS[key] = lock
    return lock


def _format_channels_report(items: list[dict[str, object]]) -> str:
    if not items:
        return "Hozircha majburiy kanallar yo'q."

    lines = ["Majburiy kanallar:"]
    for item in items:
        chat_id = str(item["chat_id"])
        subscribers = item["subscribers"]
        source = str(item["source"])
        limit = item["remove_after_subscribers"]
        error = item["error"]
        if subscribers is None:
            sub_text = f"aniqlanmadi ({error})"
        else:
            sub_text = str(subscribers)
        if limit is None:
            limit_text = "-"
        else:
            limit_text = str(limit)
        lines.append(
            f"- {chat_id} | obunachi: {sub_text} | limit: {limit_text} | manba: {source}"
        )
    return "\n".join(lines)


async def _build_anime_list_page(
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
        "Quyidan tanlang:"
    )
    return text, anime_list_keyboard(items, page=page, total_pages=total_pages)


async def _send_channels_panel(
    *,
    message: Message | None,
    callback_query: CallbackQuery | None,
    bot: Bot,
    db_pool: Pool,
    settings: Settings,
) -> None:
    channels = await get_effective_required_channels(
        db_pool=db_pool,
        fallback_channels=settings.required_channels,
    )
    stats = await get_channels_with_subscribers(bot=bot, channels=channels)
    text = _format_channels_report(stats)

    if message is not None:
        await message.answer(text, reply_markup=channels_manage_keyboard())
        return

    if callback_query is not None:
        if callback_query.message is not None:
            await callback_query.message.answer(text, reply_markup=channels_manage_keyboard())
        await callback_query.answer()


@router.message(StateFilter("*"), F.text.in_(STATE_ESCAPE_BUTTONS))
async def admin_buttons_skip_state(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current is None:
        raise SkipHandler()
    await state.clear()
    raise SkipHandler()


# @router.message(CommandStart())
@router.message(StateFilter(None), F.text == BTN_ADMIN_PANEL)
@router.message(Command("admin"))
async def show_admin_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Admin panel", reply_markup=admin_menu_keyboard())


@router.message(StateFilter("*"), Command("cancel"))
async def cancel_admin_flow(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Jarayon bekor qilindi.")


@router.message(StateFilter(None), F.text == BTN_ORQAGA)
async def close_admin_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Admin panel yopildi.",
        reply_markup=user_menu_keyboard(include_admin_panel=True),
    )


@router.message(StateFilter(None), F.text == BTN_ANIMELAR_SOZLASH)
async def anime_settings_menu(message: Message) -> None:
    await message.answer("Quyidagilardan birini tanlang:", reply_markup=anime_manage_keyboard())


@router.message(StateFilter(None), F.text == BTN_BARCHA_ANIMELAR)
async def all_animes_list_entry(message: Message, db_pool: Pool) -> None:
    text, markup = await _build_anime_list_page(db_pool, requested_page=1)
    await message.answer(text, reply_markup=markup)


@router.message(StateFilter(None), F.text == BTN_ANIME_OCHIRISH)
async def anime_delete_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("O'chirish turini tanlang:", reply_markup=anime_delete_keyboard())


@router.callback_query(StateFilter(None), F.data == CB_ANIME_LIST_NOOP)
async def anime_list_noop(callback_query: CallbackQuery) -> None:
    await callback_query.answer()


@router.callback_query(StateFilter(None), F.data.startswith(CB_ANIME_LIST_PAGE_PREFIX))
async def anime_list_change_page(callback_query: CallbackQuery, db_pool: Pool) -> None:
    if callback_query.data is None:
        return
    raw_page = callback_query.data.replace(CB_ANIME_LIST_PAGE_PREFIX, "", 1).strip()
    if not raw_page.isdigit():
        await callback_query.answer("Sahifa formati noto'g'ri.", show_alert=True)
        return

    text, markup = await _build_anime_list_page(db_pool, requested_page=int(raw_page))
    await callback_query.answer()
    if callback_query.message is None:
        return
    try:
        await callback_query.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        await callback_query.message.answer(text, reply_markup=markup)


@router.callback_query(StateFilter(None), F.data.startswith(CB_ANIME_LIST_ITEM_PREFIX))
async def anime_list_item_click(callback_query: CallbackQuery, db_pool: Pool) -> None:
    if callback_query.data is None:
        return
    raw_anime_id = callback_query.data.replace(CB_ANIME_LIST_ITEM_PREFIX, "", 1).strip()
    if not raw_anime_id.isdigit():
        await callback_query.answer("Anime ID noto'g'ri.", show_alert=True)
        return

    anime = await get_anime_by_id(db_pool, int(raw_anime_id))
    if anime is None:
        await callback_query.answer("Anime topilmadi.", show_alert=True)
        return
    await callback_query.answer("Anime ochildi.")
    if callback_query.message is None:
        return

    caption = (
        f"<b>{anime['title']}</b>\n\n"
        f"{anime['description']}\n\n"
        f"Kod: <code>{str(anime['code']).strip()}</code>"
    )
    await callback_query.message.answer_photo(
        photo=anime["poster_file_id"],
        caption=caption,
        reply_markup=anime_episodes_keyboard(str(anime["code"]).strip()),
    )


@router.callback_query(StateFilter(None), F.data == CB_ANIME_ADD)
async def anime_add_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.anime_add_title)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Anime nomini yuboring.")


@router.message(AdminStates.anime_add_title)
async def anime_add_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Nom bo'sh bo'lmasin. Qayta yuboring.")
        return
    await state.update_data(anime_title=title)
    await state.set_state(AdminStates.anime_add_poster)
    await message.answer("Anime rasmini yuboring.")


@router.message(AdminStates.anime_add_poster)
async def anime_add_poster(message: Message, state: FSMContext) -> None:
    if not message.photo:
        await message.answer("Rasm yuborish kerak.")
        return
    await state.update_data(anime_poster=message.photo[-1].file_id)
    await state.set_state(AdminStates.anime_add_description)
    await message.answer("Anime ma'lumotini yuboring.")


@router.message(AdminStates.anime_add_description)
async def anime_add_description(message: Message, state: FSMContext) -> None:
    description = (message.text or "").strip()
    if not description:
        await message.answer("Ma'lumot bo'sh bo'lmasin.")
        return

    await state.update_data(anime_description=description)
    await state.set_state(AdminStates.anime_add_release_channel)
    await message.answer("Qaysi kanalga yangi qismlar tashlansin? Username kiriting. Misol: @my_channel")


@router.message(AdminStates.anime_add_release_channel)
async def anime_add_release_channel(message: Message, state: FSMContext, db_pool: Pool) -> None:
    release_channel = _normalize_channel_username(message.text or "")
    if release_channel is None:
        await message.answer("Kanal username noto'g'ri. Misol: @my_channel")
        return

    data = await state.get_data()
    anime = await create_anime(
        pool=db_pool,
        title=data["anime_title"],
        description=data["anime_description"],
        poster_file_id=data["anime_poster"],
        release_channel_chat_id=release_channel,
        created_by=message.from_user.id,
    )
    await state.clear()
    await message.answer(
        "Anime saqlandi.\n"
        f"Nomi: {anime['title']}\n"
        "Birinchi fasl avtomatik yaratildi.\n"
        f"Kodi: <code>{anime['code']}</code>\n"
        f"Yangi qism kanali: {anime['release_channel_chat_id']}"
    )


@router.callback_query(StateFilter(None), F.data == CB_EPISODE_ADD)
async def episode_add_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.episode_add_code)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Anime kodini yuboring (4 xonali).")


@router.message(AdminStates.episode_add_code)
async def episode_add_code(message: Message, state: FSMContext, db_pool: Pool) -> None:
    code = _normalize_code(message.text or "")
    anime = await get_anime_by_code(db_pool, code)
    if anime is None:
        await message.answer("Kod topilmadi. Qayta yuboring.")
        return
    await state.update_data(
        anime_id=int(anime["id"]),
        anime_code=str(anime["code"]).strip(),
        anime_title=anime["title"],
        anime_release_channel=anime["release_channel_chat_id"],
        episode_buffer=[],
    )
    await state.set_state(AdminStates.episode_collect)
    await message.answer(
        "Videolarni ketma-ket yuboring (forward bo'lsa ham bo'ladi).\n"
        "Hamma videoni yuborib bo'lgach /done yozing."
    )


@router.message(AdminStates.episode_collect, Command("done"))
async def episode_add_done(message: Message, state: FSMContext, db_pool: Pool, bot: Bot) -> None:
    lock = _get_episode_collect_lock(message)
    async with lock:
        data = await state.get_data()
        raw_pending = data.get("episode_buffer") or []
        pending: list[dict[str, object]] = [
            item for item in raw_pending if isinstance(item, dict) and item.get("file_id")
        ]
        if not pending:
            await message.answer("Hech qanday video yig'ilmadi. Avval videolarni yuboring.")
            return
        pending.sort(key=lambda item: int(item.get("order_key", 0)))
        await state.clear()

    created_by = message.from_user.id if message.from_user is not None else 0
    release_channel = data.get("anime_release_channel")
    bot_username = ""
    sponsor_channel = None
    if release_channel:
        me = await bot.get_me()
        bot_username = me.username or ""
        sponsor_channel = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)

    added_rows: list[str] = []
    for item in pending:
        episode = await add_episode_to_latest_season(
            pool=db_pool,
            anime_id=int(data["anime_id"]),
            video_file_id=str(item["file_id"]),
            caption=item.get("caption"),
            source_message_id=int(item["source_message_id"]),
            created_by=created_by,
        )
        if int(episode["season_number"]) > 1:
            added_rows.append(f"[{episode['season_number']}-fasl] [{episode['episode_number']}-qism]")
        else:
            added_rows.append(f"[{episode['episode_number']}-qism]")

        if not release_channel:
            continue
        try:
            reply_markup = None
            if bot_username:
                reply_markup = episode_watch_keyboard(
                    episode_id=int(episode["id"]),
                    bot_username=bot_username,
                    button_text="Yuklab olish",
                )

            visible_channel = sponsor_channel or release_channel
            if int(episode["season_number"]) > 1:
                episode_label = f"[{episode['season_number']}-fasl] [{episode['episode_number']}-qism]"
            else:
                episode_label = f"[{episode['episode_number']}-qism]"
            await bot.send_message(
                chat_id=release_channel,
                text=(
                    f"<b>{data['anime_title']}</b> "
                    f"{episode_label} "
                    f"{visible_channel}"
                ),
                reply_markup=reply_markup,
            )
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            await message.answer(f"Qism kanaliga yuborib bo'lmadi ({release_channel}): {exc}")

    await message.answer(
        "Qism qo'shish yakunlandi.\n"
        f"Jami: {len(added_rows)} ta\n"
        + "\n".join(added_rows)
    )


@router.message(AdminStates.episode_collect, F.video | F.document)
async def episode_collect_video(message: Message, state: FSMContext) -> None:
    file_id = _extract_episode_video_file_id(message)
    if file_id is None:
        await message.answer("Faqat video yuboring (video fayl ham bo'ladi).")
        return

    lock = _get_episode_collect_lock(message)
    async with lock:
        data = await state.get_data()
        pending = list(data.get("episode_buffer") or [])
        pending.append(
            {
                "order_key": int(message.message_id),
                "source_message_id": int(_resolve_episode_source_message_id(message)),
                "file_id": file_id,
                "caption": message.caption,
            }
        )
        await state.update_data(episode_buffer=pending)
    await message.answer(f"{len(pending)} ta video qabul qilindi. Davom eting yoki /done yozing.")



@router.message(AdminStates.episode_collect)
async def episode_collect_invalid(message: Message) -> None:
    await message.answer("Iltimos, video yuboring. Tugatish uchun /done yozing.")


@router.callback_query(StateFilter(None), F.data == CB_DELETE_EPISODE)
async def episode_delete_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.episode_delete_code)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Anime kodini yuboring (4 xonali).")


@router.message(AdminStates.episode_delete_code)
async def episode_delete_code(message: Message, state: FSMContext, db_pool: Pool) -> None:
    anime = await get_anime_by_code(db_pool, _normalize_code(message.text or ""))
    if anime is None:
        await message.answer("Anime topilmadi. Kodni qayta yuboring.")
        return

    await state.update_data(delete_anime_id=int(anime["id"]), delete_anime_title=anime["title"])
    await state.set_state(AdminStates.episode_delete_pick)
    await message.answer("Fasl-qism formatida yuboring. Masalan: 1-3")


@router.message(AdminStates.episode_delete_pick)
async def episode_delete_pick(message: Message, state: FSMContext, db_pool: Pool) -> None:
    parsed = _parse_season_episode(message.text or "")
    if parsed is None:
        await message.answer("Noto'g'ri format. Misol: 1-3")
        return

    season_number, episode_number = parsed
    data = await state.get_data()
    deleted = await delete_episode(
        pool=db_pool,
        anime_id=data["delete_anime_id"],
        season_number=season_number,
        episode_number=episode_number,
    )
    if deleted is None:
        await message.answer("Bunday fasl/qism topilmadi. Qayta kiriting.")
        return

    await state.clear()
    await message.answer(f"[{season_number}-fasl] [{episode_number}-qism] o'chirildi.")


@router.callback_query(StateFilter(None), F.data == CB_DELETE_ANIME_FULL)
async def anime_delete_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.anime_delete_code)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("To'liq o'chiriladigan anime kodini yuboring.")


@router.message(AdminStates.anime_delete_code)
async def anime_delete_code(message: Message, state: FSMContext, db_pool: Pool) -> None:
    code = _normalize_code(message.text or "")
    deleted = await delete_anime_by_code(db_pool, code)
    if deleted is None:
        await message.answer("Anime topilmadi. Kodni qayta yuboring.")
        return

    await state.clear()
    await message.answer(
        f"Anime to'liq o'chirildi: {deleted['title']} (kod: <code>{deleted['code']}</code>)."
    )


@router.callback_query(StateFilter(None), F.data == CB_ANIME_EDIT)
async def anime_edit_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.anime_edit_code)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Tahrirlanadigan anime kodini yuboring.")


@router.message(AdminStates.anime_edit_code)
async def anime_edit_pick(message: Message, state: FSMContext, db_pool: Pool) -> None:
    anime = await get_anime_by_code(db_pool, _normalize_code(message.text or ""))
    if anime is None:
        await message.answer("Anime kodi topilmadi.")
        return
    await state.update_data(anime_id=int(anime["id"]), anime_code=str(anime["code"]).strip())
    await state.set_state(AdminStates.anime_edit_field)
    await message.answer("Nimani tahrirlaysiz?", reply_markup=anime_edit_field_keyboard())


@router.callback_query(
    AdminStates.anime_edit_field,
    F.data.in_(
        {
            CB_ANIME_EDIT_FIELD_TITLE,
            CB_ANIME_EDIT_FIELD_DESCRIPTION,
            CB_ANIME_EDIT_FIELD_POSTER,
        }
    ),
)
async def anime_edit_field(callback_query: CallbackQuery, state: FSMContext) -> None:
    if callback_query.data == CB_ANIME_EDIT_FIELD_TITLE:
        await state.update_data(edit_field="title")
        await state.set_state(AdminStates.anime_edit_text)
        text = "Yangi nomni yuboring."
    elif callback_query.data == CB_ANIME_EDIT_FIELD_DESCRIPTION:
        await state.update_data(edit_field="description")
        await state.set_state(AdminStates.anime_edit_text)
        text = "Yangi ma'lumotni yuboring."
    else:
        await state.update_data(edit_field="poster_file_id")
        await state.set_state(AdminStates.anime_edit_photo)
        text = "Yangi rasmni yuboring."

    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer(text)


@router.message(AdminStates.anime_edit_text)
async def anime_edit_text(message: Message, state: FSMContext, db_pool: Pool) -> None:
    value = (message.text or "").strip()
    if not value:
        await message.answer("Matn bo'sh bo'lmasin.")
        return
    data = await state.get_data()
    await update_anime_field(db_pool, data["anime_id"], data["edit_field"], value)
    await state.clear()
    await message.answer("Anime ma'lumoti yangilandi.")


@router.message(AdminStates.anime_edit_photo)
async def anime_edit_photo(message: Message, state: FSMContext, db_pool: Pool) -> None:
    if not message.photo:
        await message.answer("Rasm yuboring.")
        return
    data = await state.get_data()
    await update_anime_field(
        db_pool,
        data["anime_id"],
        "poster_file_id",
        message.photo[-1].file_id,
    )
    await state.clear()
    await message.answer("Anime rasmi yangilandi.")


@router.callback_query(StateFilter(None), F.data == CB_SEASON_ADD)
async def season_add_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.season_add_code)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Anime kodini yuboring.")


@router.message(AdminStates.season_add_code)
async def season_add_code(message: Message, state: FSMContext, db_pool: Pool) -> None:
    anime = await get_anime_by_code(db_pool, _normalize_code(message.text or ""))
    if anime is None:
        await message.answer("Anime topilmadi. Kodni qayta kiriting.")
        return
    await state.update_data(anime_id=int(anime["id"]), anime_code=str(anime["code"]).strip())
    await state.set_state(AdminStates.season_add_title)
    await message.answer("Yangi fasl nomini yuboring.")


@router.message(AdminStates.season_add_title)
async def season_add_title(message: Message, state: FSMContext) -> None:
    value = (message.text or "").strip()
    if not value:
        await message.answer("Nom bo'sh bo'lmasin.")
        return
    await state.update_data(season_title=value)
    await state.set_state(AdminStates.season_add_poster)
    await message.answer("Fasl rasmini yuboring.")


@router.message(AdminStates.season_add_poster)
async def season_add_poster(message: Message, state: FSMContext) -> None:
    if not message.photo:
        await message.answer("Rasm yuboring.")
        return
    await state.update_data(season_poster=message.photo[-1].file_id)
    await state.set_state(AdminStates.season_add_description)
    await message.answer("Fasl ma'lumotini yuboring.")


@router.message(AdminStates.season_add_description)
async def season_add_description(message: Message, state: FSMContext, db_pool: Pool) -> None:
    description = (message.text or "").strip()
    if not description:
        await message.answer("Ma'lumot bo'sh bo'lmasin.")
        return
    data = await state.get_data()
    season = await add_season(
        pool=db_pool,
        anime_id=data["anime_id"],
        title=data["season_title"],
        description=description,
        poster_file_id=data["season_poster"],
        created_by=message.from_user.id,
    )
    await state.clear()
    await message.answer(
        f"Yangi fasl qo'shildi: Fasl {season['season_number']}\nAnime kodi: <code>{data['anime_code']}</code>"
    )


@router.message(StateFilter(None), F.text == BTN_XABAR_YUBORISH)
async def broadcast_start(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminStates.broadcast_wait_message)
    await message.answer("Yuboriladigan xabarni yuboring (forward yoki oddiy).")


@router.message(AdminStates.broadcast_wait_message)
async def broadcast_send(message: Message, state: FSMContext, db_pool: Pool, bot: Bot) -> None:
    user_ids = await list_user_ids(pool=db_pool, exclude_user_id=message.from_user.id)
    source_chat_id, source_message_id = _resolve_broadcast_source(message)
    fallback_source_chat_id = message.chat.id
    fallback_source_message_id = message.message_id
    source_from_forward = (
        source_chat_id != fallback_source_chat_id
        or source_message_id != fallback_source_message_id
    )
    reply_markup = message.reply_markup
    success = 0
    failed = 0
    source_copy_failed = False
    for user_id in user_ids:
        try:
            await bot.copy_message(
                chat_id=user_id,
                from_chat_id=source_chat_id,
                message_id=source_message_id,
                reply_markup=reply_markup,
            )
            success += 1
        except TelegramForbiddenError:
            failed += 1
            await mark_user_blocked(pool=db_pool, user_id=user_id, is_blocked=True)
        except TelegramBadRequest:
            if source_from_forward:
                failed += 1
                source_copy_failed = True
                continue
            if source_chat_id == fallback_source_chat_id and source_message_id == fallback_source_message_id:
                failed += 1
                continue

            try:
                await bot.copy_message(
                    chat_id=user_id,
                    from_chat_id=fallback_source_chat_id,
                    message_id=fallback_source_message_id,
                    reply_markup=reply_markup,
                )
                success += 1
            except TelegramForbiddenError:
                failed += 1
                await mark_user_blocked(pool=db_pool, user_id=user_id, is_blocked=True)
            except TelegramBadRequest:
                failed += 1

    await state.clear()
    status_text = f"Yuborish yakunlandi.\nMuvaffaqiyatli: {success}\nXatolik: {failed}"
    if source_copy_failed:
        status_text += (
            "\nForward qilingan original postdan copy qilib bo'lmadi. "
            "Botni manba kanalga admin qilib qo'ying yoki xabarni bot orqali qayta post qiling."
        )
    await message.answer(status_text)


@router.message(StateFilter(None), F.text == BTN_POST_TAYYORLASH)
async def post_prepare_menu(message: Message) -> None:
    await message.answer("Post turini tanlang:", reply_markup=post_prepare_keyboard())


@router.callback_query(StateFilter(None), F.data == CB_POST_BACK)
async def post_menu_back(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Post menyusidan chiqildi.")


@router.callback_query(StateFilter(None), F.data == CB_POST_FULL)
async def post_full_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.post_full_channel)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Kanal username kiriting. Misol: @my_channel")


@router.message(AdminStates.post_full_channel)
async def post_full_channel(message: Message, state: FSMContext) -> None:
    channel = _normalize_channel_username(message.text or "")
    if channel is None:
        await message.answer("Kanal username noto'g'ri. Misol: @my_channel")
        return
    await state.update_data(post_channel=channel)
    await state.set_state(AdminStates.post_full_code)
    await message.answer("Anime kodini kiriting.")


@router.message(AdminStates.post_full_code)
async def post_full_send(message: Message, state: FSMContext, db_pool: Pool, bot: Bot) -> None:
    anime = await get_anime_by_code(db_pool, _normalize_code(message.text or ""))
    if anime is None:
        await message.answer("Anime topilmadi. Kodni qayta kiriting.")
        return

    data = await state.get_data()
    channel = data["post_channel"]
    sponsor_channel = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)
    visible_channel = sponsor_channel or channel
    caption = (
        f"<b>Nomi: {anime['title']}</b>\n\n"
        f"{anime['description']}\n\n"
        f"Kanal: {visible_channel}\n"
        f"Kod: <code>{str(anime['code']).strip()}</code>"
    )
    me = await bot.get_me()
    bot_username = me.username or ""
    try:
        await bot.send_photo(
            chat_id=channel,
            photo=anime["poster_file_id"],
            caption=caption,
            reply_markup=anime_episodes_keyboard(
                str(anime["code"]).strip(),
                bot_username=bot_username,
                view_button_text="✨Tomosha qilish✨",
            ),
        )
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await message.answer(f"Kanalga yuborib bo'lmadi: {exc}")
        return

    await state.clear()
    await message.answer("To'liq anime posti kanalga yuborildi.")


@router.callback_query(StateFilter(None), F.data == CB_POST_ONGOING)
async def post_ongoing_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.post_ongoing_channel)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Kanal username kiriting. Misol: @my_channel")


@router.message(AdminStates.post_ongoing_channel)
async def post_ongoing_channel(message: Message, state: FSMContext) -> None:
    channel = _normalize_channel_username(message.text or "")
    if channel is None:
        await message.answer("Kanal username noto'g'ri. Misol: @my_channel")
        return
    await state.update_data(post_channel=channel)
    await state.set_state(AdminStates.post_ongoing_code)
    await message.answer("Anime kodini kiriting.")


@router.message(AdminStates.post_ongoing_code)
async def post_ongoing_code(message: Message, state: FSMContext, db_pool: Pool) -> None:
    anime = await get_anime_by_code(db_pool, _normalize_code(message.text or ""))
    if anime is None:
        await message.answer("Anime topilmadi.")
        return
    await state.update_data(
        ongoing_anime_id=int(anime["id"]),
        ongoing_anime_title=anime["title"],
        ongoing_anime_code=str(anime["code"]).strip(),
    )
    await state.set_state(AdminStates.post_ongoing_photo)
    await message.answer("Yangi qism postiga rasm yuboring.")


@router.message(AdminStates.post_ongoing_photo)
async def post_ongoing_send(message: Message, state: FSMContext, db_pool: Pool, bot: Bot) -> None:
    if not message.photo:
        await message.answer("Rasm yuboring.")
        return
    data = await state.get_data()
    latest_episode = await get_latest_episode(db_pool, data["ongoing_anime_id"])
    if latest_episode is None:
        episode_text = "Qism hali qo'shilmagan."
    else:
        if int(latest_episode["season_number"]) > 1:
            episode_text = (
                f"Fasl {latest_episode['season_number']} | "
                f"Qism {latest_episode['episode_number']}"
            )
        else:
            episode_text = f"Qism {latest_episode['episode_number']}"

    sponsor_channel = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)
    sponsor_line = f"\nHomiy: {sponsor_channel}" if sponsor_channel else ""

    caption = (
        "<b>Yangi qism chiqdi!</b>\n"
        f"Anime: {data['ongoing_anime_title']}\n"
        f"Kod: <code>{data['ongoing_anime_code']}</code>\n"
        f"{episode_text}"
        f"{sponsor_line}"
    )
    me = await bot.get_me()
    bot_username = me.username or ""
    try:
        await bot.send_photo(
            chat_id=data["post_channel"],
            photo=message.photo[-1].file_id,
            caption=caption,
            reply_markup=anime_episodes_keyboard(
                data["ongoing_anime_code"],
                bot_username=bot_username,
                view_button_text="✨Tomosha qilish✨",
            ),
        )
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await message.answer(f"Kanalga yuborib bo'lmadi: {exc}")
        return

    await state.clear()
    await message.answer("Yangi qism posti yuborildi.")


@router.message(StateFilter(None), F.text == BTN_KANALLAR)
async def channels_panel_entry(message: Message, bot: Bot, db_pool: Pool, settings: Settings) -> None:
    await _send_channels_panel(
        message=message,
        callback_query=None,
        bot=bot,
        db_pool=db_pool,
        settings=settings,
    )


@router.message(StateFilter(None), F.text == BTN_HOMIY_KANAL)
async def sponsor_channel_start(message: Message, state: FSMContext, db_pool: Pool) -> None:
    current = await get_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY)
    await state.set_state(AdminStates.sponsor_channel_set)
    if current:
        await message.answer(
            f"Joriy homiy kanal: {current}\nYangi username yuboring. Misol: @my_channel"
        )
        return
    await message.answer("Homiy kanal username kiriting. Misol: @my_channel")


@router.message(AdminStates.sponsor_channel_set)
async def sponsor_channel_save(message: Message, state: FSMContext, db_pool: Pool) -> None:
    sponsor_channel = _normalize_channel_username(message.text or "")
    if sponsor_channel is None:
        await message.answer("Kanal username noto'g'ri. Misol: @my_channel")
        return

    await set_bot_setting(db_pool, SPONSOR_CHANNEL_SETTING_KEY, sponsor_channel)
    await state.clear()
    await message.answer(f"Homiy kanal saqlandi: {sponsor_channel}")


@router.callback_query(StateFilter(None), F.data == CB_CHANNELS_REFRESH)
async def channels_refresh(
    callback_query: CallbackQuery, bot: Bot, db_pool: Pool, settings: Settings
) -> None:
    await _send_channels_panel(
        message=None,
        callback_query=callback_query,
        bot=bot,
        db_pool=db_pool,
        settings=settings,
    )


@router.callback_query(StateFilter(None), F.data == CB_CHANNELS_ADD)
async def channels_add_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.channel_add_chat_id)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Kanal username kiriting. Misol: @my_channel")


@router.message(AdminStates.channel_add_chat_id)
async def channels_add_chat_id(message: Message, state: FSMContext) -> None:
    chat_id = _normalize_channel_username(message.text or "")
    if chat_id is None:
        await message.answer("Kanal username noto'g'ri. Misol: @my_channel")
        return
    await state.update_data(channel_chat_id=chat_id)
    await state.set_state(AdminStates.channel_add_join_url)
    await message.answer("Join link yuboring yoki '-' deb yuboring.")


@router.message(AdminStates.channel_add_join_url)
async def channels_add_join_url(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    join_url = None if text == "-" else text
    await state.update_data(channel_join_url=join_url)
    await state.set_state(AdminStates.channel_add_limit)
    await message.answer("Limit kiriting (0 = limitsiz).")


@router.message(AdminStates.channel_add_limit)
async def channels_add_limit(
    message: Message,
    state: FSMContext,
    db_pool: Pool,
    bot: Bot,
    settings: Settings,
) -> None:
    raw_limit = (message.text or "").strip()
    if not raw_limit.isdigit():
        await message.answer("Limit son bo'lishi kerak.")
        return

    limit_value = int(raw_limit)
    remove_after = None if limit_value == 0 else limit_value
    data = await state.get_data()
    chat_id = data["channel_chat_id"]
    try:
        await bot.get_chat(chat_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        await message.answer(
            "Kanal topilmadi yoki bot kira olmayapti.\n"
            "Iltimos, to'g'ri @username kiriting va botni kanalga admin qiling."
        )
        await state.set_state(AdminStates.channel_add_chat_id)
        return

    await upsert_required_channel(
        pool=db_pool,
        chat_id=chat_id,
        join_url=data["channel_join_url"],
        remove_after_subscribers=remove_after,
        created_by=message.from_user.id,
    )
    await state.clear()
    await message.answer("Kanal saqlandi.")
    await _send_channels_panel(
        message=message,
        callback_query=None,
        bot=bot,
        db_pool=db_pool,
        settings=settings,
    )


@router.callback_query(StateFilter(None), F.data == CB_CHANNELS_REMOVE)
async def channels_remove_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.channel_remove_chat_id)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("O'chiriladigan kanal username kiriting. Misol: @my_channel")


@router.message(AdminStates.channel_remove_chat_id)
async def channels_remove(
    message: Message,
    state: FSMContext,
    db_pool: Pool,
    bot: Bot,
    settings: Settings,
) -> None:
    chat_id = _normalize_channel_reference(message.text or "")
    if chat_id is None:
        await message.answer("Kanal username noto'g'ri. Misol: @my_channel")
        return

    removed = await deactivate_required_channel(
        pool=db_pool,
        chat_id=chat_id,
    )
    await state.clear()
    if removed:
        await message.answer("Kanal o'chirildi (aktiv ro'yxatdan).")
    else:
        await message.answer("Bunday aktiv kanal topilmadi.")
    await _send_channels_panel(
        message=message,
        callback_query=None,
        bot=bot,
        db_pool=db_pool,
        settings=settings,
    )


@router.message(StateFilter(None), F.text == BTN_ADMINLAR)
async def admins_panel_entry(message: Message) -> None:
    await message.answer("Adminlar bo'limi:", reply_markup=admins_manage_keyboard())


@router.message(StateFilter(None), F.text == BTN_STATISTIKA)
async def show_statistics(message: Message, db_pool: Pool) -> None:
    stats = await get_dashboard_stats(db_pool)

    text = (
        "<b>Bot statistikasi</b>\n\n"
        f"Obunachilar: {stats['subscribers_total']}\n"
        f"So'nggi 1 oydagi obunachilar: {stats['subscribers_last_30d']}\n"
        f"Animelar (faslsiz): {stats['animes_total']}\n"
        f"Kunlik o'rtacha faol foydalanuvchilar: {stats['avg_daily_active_30d']}"
    )
    await message.answer(text)


@router.callback_query(StateFilter(None), F.data == CB_ADMINS_LIST)
async def admins_list(
    callback_query: CallbackQuery,
    db_pool: Pool,
    settings: Settings,
) -> None:
    admin_ids = sorted(await get_all_admin_ids(db_pool, settings.admin_ids_set))
    text = "Adminlar:\n" + "\n".join(f"- {admin_id}" for admin_id in admin_ids)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer(text)


@router.callback_query(StateFilter(None), F.data == CB_ADMINS_ADD)
async def admins_add_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.admin_add_user_id)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("Qo'shiladigan admin user_id kiriting.")


@router.message(AdminStates.admin_add_user_id)
async def admins_add_user(message: Message, state: FSMContext, db_pool: Pool) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Faqat raqamli user_id yuboring.")
        return
    user_id = int(raw)
    await add_admin(pool=db_pool, user_id=user_id, added_by=message.from_user.id)
    await state.clear()
    await message.answer(f"Admin qo'shildi: {user_id}")


@router.callback_query(StateFilter(None), F.data == CB_ADMINS_REMOVE)
async def admins_remove_start(callback_query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.admin_remove_user_id)
    await callback_query.answer()
    if callback_query.message is not None:
        await callback_query.message.answer("O'chiriladigan admin user_id kiriting.")


@router.message(AdminStates.admin_remove_user_id)
async def admins_remove_user(message: Message, state: FSMContext, db_pool: Pool) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Faqat raqamli user_id yuboring.")
        return
    user_id = int(raw)
    if user_id == message.from_user.id:
        await message.answer("O'zingizni o'chirish mumkin emas.")
        return

    removed = await remove_admin(pool=db_pool, user_id=user_id)
    await state.clear()
    if removed:
        await message.answer(f"Admin o'chirildi: {user_id}")
    else:
        await message.answer("Bunday admin topilmadi.")


@router.message(StateFilter(None), F.text.in_(ADMIN_MENU_BUTTONS))
async def admin_unknown_button(message: Message) -> None:
    await message.answer("Bo'lim tanlandi, lekin handler topilmadi.")


@router.message(StateFilter("*"))
async def admin_state_guard(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current is None:
        raise SkipHandler()
    text = (message.text or "").strip()
    if text in {BTN_ANIME_QIDIRISH, BTN_RANDOM_ANIME, BTN_BARCHA_ANIMELAR} or text.startswith("/start"):
        await state.clear()
        raise SkipHandler()
    if message.chat.type == ChatType.PRIVATE:
        await message.answer("Joriy jarayon uchun to'g'ri format yuboring yoki /cancel bosing.")


@router.callback_query(StateFilter("*"))
async def admin_callback_state_guard(callback_query: CallbackQuery, state: FSMContext) -> None:
    current = await state.get_state()
    if current is None:
        raise SkipHandler()
    await callback_query.answer("Jarayon davom etmoqda. Avval /cancel bosing.", show_alert=True)
# ✨Tomosha qilish✨ ▸ Yuklab olish ◂




