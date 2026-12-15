"""Configuracion centralizada, leida de .env."""

from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
CHROMA_DIR = ROOT / ".chroma"
DRAFTS_DIR = ROOT / "salidas" / "borradores"
CACHE_DIR = ROOT / ".cache"

# Deben coincidir con data/politicas.md.
LABOR_RATE_EUR = Decimal("48")
VAT_RATE = Decimal("0.21")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    openrouter_api_key: str = ""
    # Si esta definida, tiene prioridad sobre OPENROUTER_API_KEY (que puede ser la gratuita).
    openrouter_paid_api_key: str = ""
    openrouter_model: str = ""
    openrouter_judge_model: str = ""
    # Cualquier servidor compatible con OpenAI; el chequeo de saldo solo aplica a OpenRouter.
    llm_base_url: str = "https://openrouter.ai/api/v1"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = ""
    # Topes de una ejecucion (ver limits.py y docs/dev/como-ejecutar.md).
    max_steps: int = 30
    max_llm_calls: int = 15
    max_run_seconds: float = 120
    max_tokens_per_run: int = 120_000
    # Tope compartido por agente, juez y reintentos de una misma peticion.
    max_tokens_per_request: int = 250_000
    max_output_tokens: int = 8000
    min_remaining_usd: float = 0.30
    request_timeout_s: float = 60
    # Claves gratuitas: los limites son por numero de peticiones, no por tokens (ratelimit.py).
    requests_per_minute: int = 12
    daily_request_cap: int = 40
    llm_cache: bool = True
    # Cache de respuestas del LLM y contador diario (ignorado por git).
    cache_dir: Path = CACHE_DIR
    # auto: el juez LLM solo cuando C4/C5 no se pueden resolver en codigo; siempre; nunca.
    judge_mode: Literal["auto", "siempre", "nunca"] = "auto"
    # auto: reglas en lo evidente y una llamada pequena al modelo en lo ambiguo; siempre; reglas.
    triage_mode: Literal["auto", "siempre", "reglas"] = "auto"
    triage_model: str = ""
    # Evaluacion por lotes (evals/run_eval.py). El precio es una mezcla conservadora de
    # entrada y salida por millon de tokens; ajustalo al modelo real.
    eval_price_per_mtok_usd: float = 3.0
    eval_max_usd: float = 2.0

    @model_validator(mode="after")
    def _prefer_paid_key(self) -> "Settings":
        if self.openrouter_paid_api_key:
            self.openrouter_api_key = self.openrouter_paid_api_key
        return self


def get_settings() -> Settings:
    return Settings()
