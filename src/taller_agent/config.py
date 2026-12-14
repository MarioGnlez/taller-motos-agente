"""Configuracion centralizada, leida de .env."""

from decimal import Decimal
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
CHROMA_DIR = ROOT / ".chroma"
DRAFTS_DIR = ROOT / "salidas" / "borradores"

# Deben coincidir con data/politicas.md.
LABOR_RATE_EUR = Decimal("48")
VAT_RATE = Decimal("0.21")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    openrouter_api_key: str = ""
    openrouter_model: str = ""
    openrouter_judge_model: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = ""


def get_settings() -> Settings:
    return Settings()
