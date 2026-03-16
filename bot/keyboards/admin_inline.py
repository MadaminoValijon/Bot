from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CB_ANIME_ADD = "adm:anime:add"
CB_EPISODE_ADD = "adm:anime:ep_add"
CB_ANIME_EDIT = "adm:anime:edit"
CB_SEASON_ADD = "adm:anime:season_add"
CB_DELETE_EPISODE = "adm:anime:delete:episode"
CB_DELETE_ANIME_FULL = "adm:anime:delete:full"

CB_POST_FULL = "adm:post:full"
CB_POST_ONGOING = "adm:post:ongoing"
CB_POST_BACK = "adm:post:back"

CB_CHANNELS_REFRESH = "adm:ch:refresh"
CB_CHANNELS_ADD = "adm:ch:add"
CB_CHANNELS_REMOVE = "adm:ch:remove"

CB_ADMINS_LIST = "adm:admins:list"
CB_ADMINS_ADD = "adm:admins:add"
CB_ADMINS_REMOVE = "adm:admins:remove"

CB_ANIME_EDIT_FIELD_TITLE = "adm:anime:edit:title"
CB_ANIME_EDIT_FIELD_DESCRIPTION = "adm:anime:edit:description"
CB_ANIME_EDIT_FIELD_POSTER = "adm:anime:edit:poster"

CB_ANIME_LIST_PAGE_PREFIX = "adm:anime:list:p:"
CB_ANIME_LIST_ITEM_PREFIX = "adm:anime:list:i:"
CB_ANIME_LIST_NOOP = "adm:anime:list:noop"


def anime_manage_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Anime qo'shish", callback_data=CB_ANIME_ADD)],
            [InlineKeyboardButton(text="📥 Qism qo'shish", callback_data=CB_EPISODE_ADD)],
            [InlineKeyboardButton(text="✏️ Anime tahrirlash", callback_data=CB_ANIME_EDIT)],
            [InlineKeyboardButton(text="📝 Fasl qo'shish", callback_data=CB_SEASON_ADD)],
        ]
    )


def anime_delete_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Qismni o'chirish", callback_data=CB_DELETE_EPISODE)],
            [InlineKeyboardButton(text="Animeni to'liq o'chirish", callback_data=CB_DELETE_ANIME_FULL)],
        ]
    )


def anime_edit_field_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Nomi", callback_data=CB_ANIME_EDIT_FIELD_TITLE)],
            [InlineKeyboardButton(text="Ma'lumoti", callback_data=CB_ANIME_EDIT_FIELD_DESCRIPTION)],
            [InlineKeyboardButton(text="Rasmi", callback_data=CB_ANIME_EDIT_FIELD_POSTER)],
        ]
    )


def post_prepare_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Tugallangan anime posti", callback_data=CB_POST_FULL)],
            [InlineKeyboardButton(text="Ongoing qism posti", callback_data=CB_POST_ONGOING)],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data=CB_POST_BACK)],
        ]
    )


def channels_manage_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Yangilash", callback_data=CB_CHANNELS_REFRESH)],
            [InlineKeyboardButton(text="➕ Kanal qo'shish", callback_data=CB_CHANNELS_ADD)],
            [InlineKeyboardButton(text="🗑️ Kanal o'chirish", callback_data=CB_CHANNELS_REMOVE)],
        ]
    )


def admins_manage_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📋 Adminlar ro'yxati", callback_data=CB_ADMINS_LIST)],
            [InlineKeyboardButton(text="➕ Admin qo'shish", callback_data=CB_ADMINS_ADD)],
            [InlineKeyboardButton(text="🗑️ Admin o'chirish", callback_data=CB_ADMINS_REMOVE)],
        ]
    )


def anime_list_keyboard(
    items: list[dict[str, object]],
    *,
    page: int,
    total_pages: int,
) -> InlineKeyboardMarkup:
    keyboard: list[list[InlineKeyboardButton]] = []
    for item in items:
        title = str(item["title"])
        if len(title) > 36:
            title = f"{title[:33]}..."
        code = str(item["code"])
        anime_id = int(item["id"])
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"{title} | {code}",
                    callback_data=f"{CB_ANIME_LIST_ITEM_PREFIX}{anime_id}",
                )
            ]
        )

    if total_pages > 1:
        nav_row: list[InlineKeyboardButton] = []
        if page > 1:
            nav_row.append(
                InlineKeyboardButton(
                    text="⬅️ Oldingi",
                    callback_data=f"{CB_ANIME_LIST_PAGE_PREFIX}{page - 1}",
                )
            )
        else:
            nav_row.append(InlineKeyboardButton(text="·", callback_data=CB_ANIME_LIST_NOOP))

        nav_row.append(
            InlineKeyboardButton(
                text=f"{page}/{total_pages}",
                callback_data=CB_ANIME_LIST_NOOP,
            )
        )

        if page < total_pages:
            nav_row.append(
                InlineKeyboardButton(
                    text="Keyingi ➡️",
                    callback_data=f"{CB_ANIME_LIST_PAGE_PREFIX}{page + 1}",
                )
            )
        else:
            nav_row.append(InlineKeyboardButton(text="·", callback_data=CB_ANIME_LIST_NOOP))
        keyboard.append(nav_row)

    return InlineKeyboardMarkup(inline_keyboard=keyboard)
