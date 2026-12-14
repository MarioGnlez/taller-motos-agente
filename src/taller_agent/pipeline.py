"""Ejecucion de una peticion: invoca al agente y devuelve el presupuesto con sus metadatos."""

import argparse
import logging
from dataclasses import dataclass

import openai

from taller_agent import tracing
from taller_agent.agent import ConfigError, build_agent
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


def _user_message(text: str, feedback: list[str] | None) -> str:
    if not feedback:
        return text
    corrections = "\n".join(f"- {item}" for item in feedback)
    return (
        f"{text}\n\nEl intento anterior tenia estos fallos. Corrigelos en el nuevo borrador:\n"
        f"{corrections}"
    )


def run_request(
    text: str, version: str = "v1", feedback: list[str] | None = None, intento: int = 1
) -> RunResult:
    """Pasa la peticion al agente. `feedback` son las correcciones del verificador."""
    agent = build_agent(version)
    trace_id = tracing.new_trace_id()
    handler = tracing.create_handler(trace_id)
    config = {"callbacks": [handler]} if handler else {}
    payload = {"messages": [{"role": "user", "content": _user_message(text, feedback)}]}
    try:
        with tracing.trace_attributes(version, intento):
            result = agent.invoke(payload, config=config)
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
    presupuesto = result["structured_response"]
    tracing.score(trace_id, "tipo_peticion", presupuesto.tipo_peticion.value)
    tracing.flush()
    return RunResult(presupuesto, intentos=intento, fuentes=presupuesto.fuentes, trace_id=trace_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera un borrador de presupuesto.")
    parser.add_argument("peticion", help="Texto de la peticion del cliente")
    parser.add_argument("--version", default="v1", help="Version del agente (por defecto v1)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        result = run_request(args.peticion, version=args.version)
    except (ConfigError, AgentApiError) as exc:
        raise SystemExit(f"Error: {exc}") from exc
    logger.info("Traza: %s", result.trace_id or "sin trazas")
    print(result.presupuesto.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
