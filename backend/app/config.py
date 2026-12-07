"""Configuracoes tipadas da API carregadas via variaveis de ambiente / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_REGIONS: tuple[str, ...] = ("BR", "NA", "EUW", "EUNE", "LAN", "KR")
MAX_MEMBERS_PER_TEAM = 30
_BACKEND_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="postgresql://lider:lider@127.0.0.1:5432/lider",
        alias="DATABASE_URL",
    )
    test_database_url: str = Field(
        default="postgresql://lider:lider@127.0.0.1:5432/lider_test",
        alias="TEST_DATABASE_URL",
    )

    jwt_secret: str = Field(
        default="troque-por-um-segredo-aleatorio-seguro-antes-de-rodar",
        alias="JWT_SECRET",
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_minutes: int = Field(default=15, ge=1, le=1440, alias="ACCESS_TOKEN_MINUTES")
    refresh_token_days: int = Field(default=30, ge=1, le=365, alias="REFRESH_TOKEN_DAYS")

    riot_mode: Literal["fake", "real"] = Field(default="fake", alias="RIOT_MODE")
    riot_api_key: str = Field(default="", alias="RIOT_API_KEY")
    riot_timeout_seconds: float = Field(default=10.0, gt=0, le=60, alias="RIOT_TIMEOUT_SECONDS")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Logos dos times (Etapa 4). Em dev: pasta local servida pela própria API em /media.
    # Em produção: troque o armazenamento por S3/R2 + CDN e aponte LOGO_BASE_URL para o CDN.
    logo_storage_dir: str = Field(default="storage", alias="LOGO_STORAGE_DIR")
    logo_base_url: str = Field(default="http://127.0.0.1:8000/media", alias="LOGO_BASE_URL")
    logo_max_bytes: int = Field(default=2 * 1024 * 1024, ge=1024, alias="LOGO_MAX_BYTES")
    logo_size_px: int = Field(default=512, ge=64, le=2048, alias="LOGO_SIZE_PX")
    logo_uploads_per_hour: int = Field(default=10, ge=1, alias="LOGO_UPLOADS_PER_HOUR")

    @field_validator("logo_base_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if len(value.strip()) < 16:
            raise ValueError("JWT_SECRET precisa ter pelo menos 16 caracteres.")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
