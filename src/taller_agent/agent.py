"""Construccion del agente DeepAgents que prepara el borrador de presupuesto."""

import logging
from pathlib import Path

from deepagents import create_deep_agent
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from taller_agent.config import get_settings
from taller_agent.llm_cache import CACHE_FILE, open_cache
from taller_agent.ratelimit import MAX_RETRIES, call_with_429_retry, get_gate
from taller_agent.schemas import Presupuesto
from taller_agent.tools import TOOLS

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).parent / "prompts"


class ConfigError(RuntimeError):
    """Falta configuracion imprescindible en .env."""


def load_prompt(version: str) -> str:
    path = PROMPTS_DIR / f"{version}.md"
    if not path.is_file():
        raise ConfigError(f"No existe el prompt de la version {version!r} ({path.name}).")
    return path.read_text(encoding="utf-8")


class RetryingChatOpenAI(ChatOpenAI):
    """ChatOpenAI cuyos 429 se tratan aqui: el cliente HTTP no reintenta (max_retries=0)."""

    retries_429: int = MAX_RETRIES

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return call_with_429_retry(
            lambda: super(RetryingChatOpenAI, self)._generate(
                messages, stop=stop, run_manager=run_manager, **kwargs
            ),
            gate=self.rate_limiter,
            max_retries=self.retries_429,
        )


def build_chat_model(
    model: str | None = None, max_tokens: int | None = None, retries_429: int = MAX_RETRIES
) -> ChatOpenAI:
    """Modelo segun OPENROUTER_API_KEY, OPENROUTER_MODEL (o `model`) y LLM_BASE_URL.

    Lleva el limitador de peticiones y la cache en disco: ambos solo actuan en llamadas
    reales y en aciertos, respectivamente.
    """
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise ConfigError("Falta OPENROUTER_API_KEY en el fichero .env.")
    name = model or settings.openrouter_model
    if not name:
        raise ConfigError("Falta OPENROUTER_MODEL en el fichero .env.")
    cache = open_cache(settings.cache_dir / CACHE_FILE) if settings.llm_cache else False
    return RetryingChatOpenAI(
        model=name,
        api_key=settings.openrouter_api_key,
        base_url=settings.llm_base_url,
        max_tokens=max_tokens or settings.max_output_tokens,
        timeout=settings.request_timeout_s,
        max_retries=0,
        retries_429=retries_429,
        rate_limiter=get_gate(),
        cache=cache,
    )


def build_agent(version: str = "v2", model: BaseChatModel | None = None):
    """Agente con las herramientas del taller y salida estructurada `Presupuesto`."""
    prompt = load_prompt(version)
    return create_deep_agent(
        model=model or build_chat_model(),
        tools=TOOLS,
        system_prompt=prompt,
        response_format=Presupuesto,
        name=f"agente-presupuestos-{version}",
    )
