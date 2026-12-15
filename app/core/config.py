import base64
import binascii
from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic.aliases import AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    secret_key: SecretStr = Field(
        validation_alias=AliasChoices("JWT_SECRET", "SECRET_KEY")
    )
    encryption_key: SecretStr
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    database_url: str = "postgresql+psycopg://seguros:seguros@localhost:5432/seguros"
    redis_url: str = "redis://localhost:6379/0"
    redis_cache_ttl_seconds: int = 60

    @field_validator("secret_key")
    @classmethod
    def require_long_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode()) < 32:
            raise ValueError("JWT_SECRET deve conter pelo menos 32 bytes")
        return value

    @field_validator("encryption_key")
    @classmethod
    def require_aes256_key(cls, value: SecretStr) -> SecretStr:
        try:
            key = base64.b64decode(value.get_secret_value(), validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("ENCRYPTION_KEY deve estar em Base64 válido") from None
        if len(key) != 32:
            raise ValueError("ENCRYPTION_KEY deve codificar exatamente 32 bytes")
        return value

    @field_validator(
        "access_token_expire_minutes",
        "refresh_token_expire_days",
        "redis_cache_ttl_seconds",
    )
    @classmethod
    def require_positive_duration(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Os tempos de expiração/TTL devem ser positivos")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
