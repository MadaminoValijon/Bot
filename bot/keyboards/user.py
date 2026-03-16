from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

BTN_ANIME_QIDIRISH = "\U0001F50E Anime qidirish"
BTN_RANDOM_ANIME = "\U0001F3B2 Random anime"
BTN_BARCHA_ANIMELAR = "\U0001F4DA Barcha animelar"
BTN_ADMIN_PANEL = "\U0001F6E0 Admin panel"

USER_MENU_BUTTONS = {
    BTN_ANIME_QIDIRISH,
    BTN_RANDOM_ANIME,
    BTN_BARCHA_ANIMELAR,
    BTN_ADMIN_PANEL,
}


def user_menu_keyboard(*, include_admin_panel: bool = False) -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text=BTN_ANIME_QIDIRISH),KeyboardButton(text=BTN_RANDOM_ANIME)],
        [KeyboardButton(text=BTN_BARCHA_ANIMELAR)],
    ]
    if include_admin_panel:
        keyboard.append([KeyboardButton(text=BTN_ADMIN_PANEL)])

    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Anime nomi yoki kodi",
    )
