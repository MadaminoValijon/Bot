from aiogram.fsm.state import State, StatesGroup


class PublicStates(StatesGroup):
    anime_search_query = State()
