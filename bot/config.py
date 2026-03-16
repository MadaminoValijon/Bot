import re
from functools import cached_property, lru_cache
from dataclasses import dataclass
from urllib.parse import quote_plus

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class RequiredChannel:
    chat_id: str
    join_url: str | None

    @property
    def button_text(self) -> str:
        if self.chat_id.startswith("@"):
            return self.chat_id
        return f"Channel {self.chat_id}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: SecretStr = Field(alias="BOT_TOKEN")
    bot_parse_mode: str = Field(default="HTML", alias="BOT_PARSE_MODE")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    admin_ids_raw: str = Field(default="", alias="ADMIN_IDS")
    required_channels_raw: str = Field(default="", alias="REQUIRED_CHANNELS")

    postgres_dsn: str | None = Field(
        default=None,
        validation_alias=AliasChoices("POSTGRES_DSN", "DATABASE_URL"),
    )
    postgres_host: str = Field(
        default="localhost",
        validation_alias=AliasChoices("POSTGRES_HOST", "PGHOST"),
    )
    postgres_port: int = Field(
        default=5432,
        validation_alias=AliasChoices("POSTGRES_PORT", "PGPORT"),
    )
    postgres_user: str = Field(
        default="anime_bot",
        validation_alias=AliasChoices("POSTGRES_USER", "PGUSER"),
    )
    postgres_password: SecretStr = Field(
        default=SecretStr("anime_bot_password"),
        validation_alias=AliasChoices("POSTGRES_PASSWORD", "PGPASSWORD"),
    )
    postgres_db: str = Field(
        default="anime_bot",
        validation_alias=AliasChoices("POSTGRES_DB", "PGDATABASE"),
    )
    postgres_min_pool_size: int = Field(default=1, alias="POSTGRES_MIN_POOL_SIZE")
    postgres_max_pool_size: int = Field(default=10, alias="POSTGRES_MAX_POOL_SIZE")

    @cached_property
    def admin_ids_set(self) -> set[int]:
        admin_ids: set[int] = set()
        for value in self.admin_ids_raw.split(","):
            value = value.strip()
            if not value:
                continue
            if value.isdigit():
                admin_ids.add(int(value))
        return admin_ids

    @cached_property
    def required_channels(self) -> tuple[RequiredChannel, ...]:
        channels: list[RequiredChannel] = []
        for raw_item in self.required_channels_raw.split(","):
            item = raw_item.strip()
            if not item:
                continue

            parts = [part.strip() for part in item.split("|")]
            chat_id = parts[0]
            is_username = re.fullmatch(r"@[A-Za-z0-9_]{4,32}", chat_id) is not None
            is_chat_id = re.fullmatch(r"-100\d{6,}", chat_id) is not None
            if not is_username and not is_chat_id:
                continue
            join_url: str | None = None
            if len(parts) > 1 and parts[1]:
                join_url = parts[1]
            elif chat_id.startswith("@"):
                join_url = f"https://t.me/{chat_id[1:]}"

            channels.append(RequiredChannel(chat_id=chat_id, join_url=join_url))

        return tuple(channels)

    def build_postgres_dsn(self) -> str:
        if self.postgres_dsn:
            return self.postgres_dsn

        password = quote_plus(self.postgres_password.get_secret_value())
        return (
            f"postgresql://{self.postgres_user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
