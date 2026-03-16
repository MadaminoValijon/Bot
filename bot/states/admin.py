from aiogram.fsm.state import State, StatesGroup


class AdminStates(StatesGroup):
    anime_add_title = State()
    anime_add_poster = State()
    anime_add_description = State()
    anime_add_release_channel = State()

    episode_add_code = State()
    episode_collect = State()

    anime_edit_code = State()
    anime_edit_field = State()
    anime_edit_text = State()
    anime_edit_photo = State()

    season_add_code = State()
    season_add_title = State()
    season_add_poster = State()
    season_add_description = State()

    episode_delete_code = State()
    episode_delete_pick = State()
    anime_delete_code = State()

    broadcast_wait_message = State()

    post_full_channel = State()
    post_full_code = State()

    post_ongoing_channel = State()
    post_ongoing_code = State()
    post_ongoing_photo = State()

    channel_add_chat_id = State()
    channel_add_join_url = State()
    channel_add_limit = State()
    channel_remove_chat_id = State()

    admin_add_user_id = State()
    admin_remove_user_id = State()

    sponsor_channel_set = State()
