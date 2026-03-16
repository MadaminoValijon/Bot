from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

ANIME_EPISODES_CALLBACK_PREFIX = "anime:episodes:"
ANIME_RANDOM_CALLBACK_PREFIX = "anime:random:"
ANIME_EPISODE_DEEPLINK_PREFIX = "episode_"
ANIME_LIST_PAGE_PREFIX = "anime:list:p:"
ANIME_LIST_ITEM_PREFIX = "anime:list:i:"
ANIME_LIST_NOOP = "anime:list:noop"


# `bot_username` berilsa deep-link URL ishlatiladi, aks holda callback ishlaydi.
def anime_episodes_keyboard(
    anime_code: str,
    bot_username: str | None = None,
    include_random_button: bool = False,
    view_button_text: str = "Qismlarni ko'rish",
) -> InlineKeyboardMarkup:
    if bot_username:
        view_button = InlineKeyboardButton(
            text=view_button_text,
            url=f"https://t.me/{bot_username}?start={anime_code}",
        )
    else:
        view_button = InlineKeyboardButton(
            text=view_button_text,
            callback_data=f"{ANIME_EPISODES_CALLBACK_PREFIX}{anime_code}",
        )

    row = [view_button]
    if include_random_button:
        row.append(
            InlineKeyboardButton(
                text="Random",
                callback_data=f"{ANIME_RANDOM_CALLBACK_PREFIX}{anime_code}",
            )
        )

    return InlineKeyboardMarkup(inline_keyboard=[row])


def episode_watch_keyboard(
    *,
    episode_id: int,
    bot_username: str,
    button_text: str = "Qismni tomosha qilish",
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=button_text,
                    url=f"https://t.me/{bot_username}?start={ANIME_EPISODE_DEEPLINK_PREFIX}{episode_id}",
                )
            ]
        ]
    )


def anime_list_public_keyboard(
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
                    callback_data=f"{ANIME_LIST_ITEM_PREFIX}{anime_id}",
                )
            ]
        )

    if total_pages > 1:
        nav_row: list[InlineKeyboardButton] = []
        if page > 1:
            nav_row.append(
                InlineKeyboardButton(
                    text="⬅️ Oldingi",
                    callback_data=f"{ANIME_LIST_PAGE_PREFIX}{page - 1}",
                )
            )
        else:
            nav_row.append(InlineKeyboardButton(text="·", callback_data=ANIME_LIST_NOOP))

        nav_row.append(
            InlineKeyboardButton(
                text=f"{page}/{total_pages}",
                callback_data=ANIME_LIST_NOOP,
            )
        )

        if page < total_pages:
            nav_row.append(
                InlineKeyboardButton(
                    text="Keyingi ➡️",
                    callback_data=f"{ANIME_LIST_PAGE_PREFIX}{page + 1}",
                )
            )
        else:
            nav_row.append(InlineKeyboardButton(text="·", callback_data=ANIME_LIST_NOOP))
        keyboard.append(nav_row)

    return InlineKeyboardMarkup(inline_keyboard=keyboard)
