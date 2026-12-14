"""Construccion del agente DeepAgents que prepara el borrador de presupuesto."""

import logging
from pathlib import Path

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from taller_agent.config import get_settings
from taller_agent.schemas import Presupuesto
from taller_agent.tools import TOOLS

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1"
PROMPTS_DIR = Path(__file__).parent / "prompts"


class ConfigError(RuntimeError):
    """Falta configuracion imprescindible en .env."""


def load_prompt(version: str) -> str:
    path = PROMPTS_DIR / f"{version}.md"
    if not path.is_file():
        raise ConfigError(f"No existe el prompt de la version {version!r} ({path.name}).")
    return path.read_text(encoding="utf-8")


def build_chat_model(model: str | None = None, max_tokens: int | None = None) -> ChatOpenAI:
    """Modelo de OpenRouter segun OPENROUTER_API_KEY y OPENROUTER_MODEL (o `model`)."""
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise ConfigError("Falta OPENROUTER_API_KEY en el fichero .env.")
    name = model or settings.openrouter_model
    if not name:
        raise ConfigError("Falta OPENROUTER_MODEL en el fichero .env.")
    return ChatOpenAI(
        model=name,
        api_key=settings.openrouter_api_key,
        base_url=OPENROUTER_URL,
        max_tokens=max_tokens or settings.max_output_tokens,
        timeout=settings.request_timeout_s,
        max_retries=1,
    )


def build_agent(version: str = "v1", model: BaseChatModel | None = None):
    """Agente con las herramientas del taller y salida estructurada `Presupuesto`."""
    prompt = load_prompt(version)
    return create_deep_agent(
        model=model or build_chat_model(),
        tools=TOOLS,
        system_prompt=prompt,
        response_format=Presupuesto,
        name=f"agente-presupuestos-{version}",
    )
