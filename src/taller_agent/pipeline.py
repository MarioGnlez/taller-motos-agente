"""Ejecucion de una peticion: invoca al agente y devuelve el presupuesto con sus metadatos."""

import argparse
import logging
from dataclasses import dataclass

import openai
from langgraph.errors import GraphRecursionError

from taller_agent import tracing
from taller_agent.agent import ConfigError, build_agent
from taller_agent.config import get_settings
from taller_agent.limits import BudgetExceeded, RunGuard, check_key_balance
from taller_agent.schemas import Presupuesto

logger = logging.getLogger(__name__)


class AgentApiError(RuntimeError):
    """Fallo al llamar al modelo (autenticacion, limite de uso, timeout o red)."""


@dataclass
class RunResult:
    presupuesto: Presupuesto
    intentos: int
    fuentes: list[str]
    trace_id: str | None
    llamadas: int = 0
    tokens: int = 0
    segundos: float = 0.0


def _user_message(text: str, feedback: list[str] | None) -> str:
    if not feedback:
        return text
    corrections = "\n".join(f"- {item}" for item in feedback)
    return (
        f"{text}\n\nEl intento anterior tenia estos fallos. Corrigelos en el nuevo borrador:\n"
        f"{corrections}"
    )


def run_request(
    text: str,
    version: str = "v1",
    feedback: list[str] | None = None,
    intento: int = 1,
    check_balance: bool = True,
) -> RunResult:
    """Pasa la peticion al agente. `feedback` son las correcciones del verificador.

    Lanza BudgetExceeded si se alcanza algun tope o no queda saldo; no hay que reintentarla.
    """
    if check_balance:
        check_key_balance()
    agent = build_agent(version)
    trace_id = tracing.new_trace_id()
    handler = tracing.create_handler(trace_id)
    guard = RunGuard()
    callbacks = [guard] + ([handler] if handler else [])
    config = {"callbacks": callbacks, "recursion_limit": get_settings().max_steps}
    payload = {"messages": [{"role": "user", "content": _user_message(text, feedback)}]}
    try:
        with tracing.trace_attributes(version, intento):
            result = agent.invoke(payload, config=config)
    except GraphRecursionError as exc:
        raise BudgetExceeded(
            f"Se alcanzo el tope de pasos ({config['recursion_limit']}) y se detuvo la ejecucion."
        ) from exc
    except openai.AuthenticationError as exc:
        raise AgentApiError(
            "OpenRouter rechazo la clave (401): revisa OPENROUTER_API_KEY."
        ) from exc
    except openai.RateLimitError as exc:
        raise AgentApiError("OpenRouter indica demasiadas peticiones o sin saldo (429).") from exc
    except openai.APITimeoutError as exc:
        raise AgentApiError("OpenRouter no respondio a tiempo (timeout).") from exc
    except openai.APIConnectionError as exc:
        raise AgentApiError("No se pudo conectar con OpenRouter: revisa la red.") from exc
    finally:
        tracing.flush()
        logger.info(
            "Uso: %d llamadas al modelo, %d tokens, %.1f s",
            guard.llm_calls,
            guard.tokens,
            guard.seconds,
        )
    presupuesto = result["structured_response"]
    tracing.score(trace_id, "tipo_peticion", presupuesto.tipo_peticion.value)
    tracing.flush()
    return RunResult(
        presupuesto,
        intentos=intento,
        fuentes=presupuesto.fuentes,
        trace_id=trace_id,
        llamadas=guard.llm_calls,
        tokens=guard.tokens,
        segundos=guard.seconds,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera un borrador de presupuesto.")
    parser.add_argument("peticion", help="Texto de la peticion del cliente")
    parser.add_argument("--version", default="v1", help="Version del agente (por defecto v1)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        result = run_request(args.peticion, version=args.version)
    except (ConfigError, AgentApiError, BudgetExceeded) as exc:
        raise SystemExit(f"Error: {exc}") from exc
    logger.info("Traza: %s", result.trace_id or "sin trazas")
    print(result.presupuesto.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
