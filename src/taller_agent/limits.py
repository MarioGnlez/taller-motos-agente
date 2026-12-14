"""Topes de seguridad de una ejecucion: pasos, llamadas, tokens, tiempo y saldo de la clave."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from taller_agent.config import Settings, get_settings

logger = logging.getLogger(__name__)

KEY_URL = "https://openrouter.ai/api/v1/key"
BALANCE_TIMEOUT_S = 10
# Sin usage_metadata se estima por exceso: 1 token cada 3 caracteres.
CHARS_PER_TOKEN = 3


class BudgetExceeded(RuntimeError):
    """Se alcanzo un tope de pasos, llamadas, tokens, tiempo o saldo."""


@dataclass(frozen=True)
class Limits:
    max_steps: int
    max_llm_calls: int
    max_run_seconds: float
    max_tokens_per_run: int

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "Limits":
        s = settings or get_settings()
        return cls(s.max_steps, s.max_llm_calls, s.max_run_seconds, s.max_tokens_per_run)


def _chars(value: Any) -> int:
    return len(str(value))


class RunGuard(BaseCallbackHandler):
    """Corta la ejecucion antes de la siguiente llamada si se supera algun tope.

    Va en los callbacks de la config, que los subagentes heredan. `raise_error` hace que
    LangChain propague la excepcion en lugar de registrarla y seguir.
    """

    raise_error = True
    run_inline = True

    def __init__(
        self, limits: Limits | None = None, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limits = limits or Limits.from_settings()
        self._clock = clock
        self._start = clock()
        self.llm_calls = 0
        self.tokens = 0
        self._prompt_tokens_estimate = 0

    @property
    def seconds(self) -> float:
        return self._clock() - self._start

    def _check_time(self) -> None:
        if self.seconds > self.limits.max_run_seconds:
            raise BudgetExceeded(
                f"Se alcanzo el tope de tiempo ({self.limits.max_run_seconds:g} s) y se detuvo "
                "la ejecucion."
            )

    def _check_before_llm(self, prompt_chars: int) -> None:
        self._check_time()
        if self.llm_calls >= self.limits.max_llm_calls:
            raise BudgetExceeded(
                f"Se alcanzo el tope de llamadas al modelo ({self.limits.max_llm_calls}) y se "
                "detuvo la ejecucion."
            )
        if self.tokens >= self.limits.max_tokens_per_run:
            raise BudgetExceeded(
                f"Se alcanzo el tope de tokens ({self.limits.max_tokens_per_run}) y se detuvo "
                "la ejecucion."
            )
        self.llm_calls += 1
        self._prompt_tokens_estimate = prompt_chars // CHARS_PER_TOKEN + 1

    def on_llm_start(self, serialized, prompts, **kwargs: Any) -> None:
        self._check_before_llm(_chars(prompts))

    def on_chat_model_start(self, serialized, messages, **kwargs: Any) -> None:
        self._check_before_llm(_chars(messages))

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        used = 0
        text_chars = 0
        for generations in response.generations:
            for gen in generations:
                message = getattr(gen, "message", None)
                usage = getattr(message, "usage_metadata", None)
                if usage:
                    used += usage.get("total_tokens") or (
                        usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
                    )
                else:
                    text_chars += _chars(message if message is not None else gen.text)
        if used == 0:
            used = self._prompt_tokens_estimate + text_chars // CHARS_PER_TOKEN + 1
        self.tokens += used

    def on_tool_start(self, serialized, input_str, **kwargs: Any) -> None:
        self._check_time()


def check_key_balance() -> float | None:
    """Consulta el saldo de la clave en OpenRouter (gratis). Falla cerrando.

    Devuelve el saldo en USD, o None si la clave no tiene limite. Lanza BudgetExceeded si
    queda menos de MIN_REMAINING_USD o si no se puede saber el saldo.
    """
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise BudgetExceeded("Falta OPENROUTER_API_KEY: no se puede comprobar el saldo.")
    try:
        response = httpx.get(
            KEY_URL,
            headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
            timeout=BALANCE_TIMEOUT_S,
        )
        response.raise_for_status()
        data = response.json()["data"]
        remaining = data.get("limit_remaining")
        if remaining is None:
            remaining = (data.get("effective_budget") or {}).get("remaining_usd")
        remaining = None if remaining is None else float(remaining)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        # Solo el tipo de error: el texto de la excepcion no debe arrastrar datos de la peticion.
        logger.error("No se pudo consultar el saldo de OpenRouter (%s).", type(exc).__name__)
        raise BudgetExceeded(
            "No se pudo comprobar el saldo de la clave de OpenRouter; por seguridad no se "
            "ejecuta la peticion."
        ) from None
    if remaining is None:
        logger.info("La clave de OpenRouter no tiene limite de gasto.")
        return None
    if remaining < settings.min_remaining_usd:
        raise BudgetExceeded(
            f"Saldo insuficiente en la clave de OpenRouter ({remaining:.2f} USD; minimo "
            f"{settings.min_remaining_usd:.2f} USD)."
        )
    logger.info("Saldo restante de la clave: %.2f USD", remaining)
    return remaining
