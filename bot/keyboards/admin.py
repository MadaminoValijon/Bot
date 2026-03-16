from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

BTN_STATISTIKA = "\U0001F4CA Statistika"
BTN_XABAR_YUBORISH = "\u2709\ufe0f Xabar Yuborish"
BTN_POST_TAYYORLASH = "\U0001F4EC Post tayyorlash"
BTN_ANIMELAR_SOZLASH = "\U0001F3A5 Animelar sozlash"
BTN_BARCHA_ANIMELAR = "\U0001F4DA Barcha animelar"
BTN_ANIME_OCHIRISH = "\U0001F5D1\ufe0f Anime o'chirish"
BTN_KANALLAR = "\U0001F4E2 Kanallar"
BTN_HOMIY_KANAL = "\U0001F48E Homiy kanal"
BTN_ADMINLAR = "\U0001F4CB Adminlar"
BTN_ORQAGA = "\u25C0\ufe0f Orqaga"

ADMIN_MENU_BUTTONS = {
    BTN_STATISTIKA,
    BTN_XABAR_YUBORISH,
    BTN_POST_TAYYORLASH,
    BTN_ANIMELAR_SOZLASH,
    BTN_BARCHA_ANIMELAR,
    BTN_ANIME_OCHIRISH,
    BTN_KANALLAR,
    BTN_HOMIY_KANAL,
    BTN_ADMINLAR,
}


def admin_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_STATISTIKA), KeyboardButton(text=BTN_XABAR_YUBORISH)],
            [KeyboardButton(text=BTN_POST_TAYYORLASH)],
            [KeyboardButton(text=BTN_ANIMELAR_SOZLASH), KeyboardButton(text=BTN_ANIME_OCHIRISH)],
            [KeyboardButton(text=BTN_BARCHA_ANIMELAR)],
            [
                KeyboardButton(text=BTN_KANALLAR),
                KeyboardButton(text=BTN_HOMIY_KANAL),
            ],
            [KeyboardButton(text=BTN_ADMINLAR)],
            [KeyboardButton(text=BTN_ORQAGA)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=True,
        input_field_placeholder="Admin panel",
    )
