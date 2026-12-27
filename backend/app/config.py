from datetime import datetime
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://terpspace:terpspace@localhost:5432/terpspace"
    terpspace_term: str = "202701"
    # Optional: a login with fewer rights for the API. See scripts/api-role.sql.
    api_database_url: str = ""
    # Other addresses whose pages may call the API. Blank means the local website in development
    # and none on Vercel, where the website and API share an address.
    terpspace_cors_origins: str = ""
    terpspace_stale_after_hours: int = 48
    terpspace_fixed_now: datetime | None = None
    vercel: bool = False
    # Room bookings in the daily refresh: "on" imports them, "off" deletes them, blank does neither.
    bookings: str = ""
    # Optional: a shared store, so open pages don't keep the database awake. See app/store.py.
    # Vercel's Upstash integration adds the first pair by itself.
    kv_rest_api_url: str = ""
    kv_rest_api_token: str = ""
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""
    # Turns on notifications. Vercel sends it with each scheduled run, and the push signing key is
    # derived from it, so one long random value is all there is to set.
    cron_secret: str = ""
    public_url: str = "https://terpspace-two.vercel.app"

    @field_validator("terpspace_fixed_now", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("database_url", "api_database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Managed hosts hand out postgres:// or postgresql:// URLs.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @property
    def store(self) -> tuple[str, str]:
        if self.kv_rest_api_url and self.kv_rest_api_token:
            return self.kv_rest_api_url.rstrip("/"), self.kv_rest_api_token
        return self.upstash_redis_rest_url.rstrip("/"), self.upstash_redis_rest_token

    @property
    def cors_origins(self) -> list[str]:
        value = self.terpspace_cors_origins or ("" if self.vercel else "http://localhost:3000")
        return [o.strip() for o in value.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
