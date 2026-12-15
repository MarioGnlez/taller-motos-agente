"""Ejecucion de una peticion: invoca al agente y devuelve el presupuesto con sus metadatos."""

import argparse
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import openai
from langgraph.errors import GraphRecursionError

from taller_agent import tracing
from taller_agent.agent import ConfigError, build_agent
from taller_agent.config import get_settings
from taller_agent.context import construir_contexto, normalizar_borrador
from taller_agent.limits import BudgetExceeded, Limits, RunGuard, check_key_balance
from taller_agent.schemas import Estado, Presupuesto
from taller_agent.scope import clasificar_peticion, presupuesto_fuera_de_alcance
from taller_agent.tools import guardar_borrador_fn
from taller_agent.verifier import (
    CRITERIOS,
    Judge,
    Veredicto,
    build_llm_judge,
    estado_por_criterio,
    verify,
)

logger = logging.getLogger(__name__)


class AgentApiError(RuntimeError):
    """Fallo al llamar al modelo (autenticacion, limite de uso, timeout o red)."""


class RespuestaIncompleta(RuntimeError):
    """El modelo termino sin devolver el borrador estructurado (vacio o cortado por max_tokens)."""


@dataclass
class RunResult:
    presupuesto: Presupuesto
    intentos: int
    fuentes: list[str]
    trace_id: str | None
    llamadas: int = 0
    tokens: int = 0
    segundos: float = 0.0
    fuera_de_alcance: bool = False


@dataclass
class Intento:
    numero: int
    presupuesto: Presupuesto
    veredicto: Veredicto
    trace_id: str | None


@dataclass
class VerifiedResult:
    presupuesto: Presupuesto
    intentos: list[Intento]
    trace_id: str | None
    llamadas: int = 0
    tokens: int = 0
    segundos: float = 0.0
    fuera_de_alcance: bool = False
    aprobado: bool = field(init=False)

    def __post_init__(self) -> None:
        self.aprobado = self.intentos[-1].veredicto.aprobado


def _user_message(
    text: str, feedback: list[str] | None, borrador_anterior: Presupuesto | None = None
) -> str:
    if not feedback:
        return text
    corrections = "\n".join(f"- {item}" for item in feedback)
    previous = (
        f"\n\nBorrador anterior:\n{borrador_anterior.model_dump_json()}"
        if borrador_anterior
        else ""
    )
    return (
        f"{text}{previous}\n\nEl intento anterior tenia estos fallos. Corrigelos en el nuevo "
        f"borrador:\n{corrections}"
    )


@contextmanager
def _translate_api_errors() -> Iterator[None]:
    try:
        yield
    except openai.AuthenticationError as exc:
        raise AgentApiError(
            "El servidor del modelo rechazo la clave (401): revisa OPENROUTER_API_KEY."
        ) from exc
    except openai.RateLimitError as exc:
        # Los 429 por minuto ya se reintentaron en ratelimit.py; los diarios llegan como
        # DailyLimitReached (BudgetExceeded) y no pasan por aqui.
        raise AgentApiError(
            "El servidor indica demasiadas peticiones o sin saldo (429) y se agotaron los "
            "reintentos: espera un minuto y vuelve a intentarlo."
        ) from exc
    except openai.APITimeoutError as exc:
        raise AgentApiError("El servidor del modelo no respondio a tiempo (timeout).") from exc
    except openai.APIConnectionError as exc:
        raise AgentApiError(
            "No se pudo conectar con el servidor del modelo: revisa la red."
        ) from exc


def _precompute(text: str) -> str:
    """Contexto determinista de la peticion; si falla, el agente usa las herramientas."""
    try:
        return construir_contexto(text)
    except Exception:
        logger.exception("No se pudo precalcular el contexto: el agente usara herramientas.")
        return ""


def _first_message(
    contexto: str, text: str, feedback: list[str] | None, previous: Presupuesto | None
) -> str:
    request = _user_message(text, feedback, previous)
    if not contexto:
        return request
    return (
        "Contexto precalculado por el taller con codigo (ya resuelto: no repitas estas "
        f"consultas).\n{contexto}\n\nPeticion del cliente:\n{request}"
    )


def run_request(
    text: str,
    version: str = "v1",
    feedback: list[str] | None = None,
    intento: int = 1,
    check_balance: bool = True,
    borrador_anterior: Presupuesto | None = None,
    shared: RunGuard | None = None,
    contexto: str | None = None,
) -> RunResult:
    """Pasa la peticion al agente. `feedback` son las correcciones del verificador.

    `shared` es el RunGuard de la peticion completa (agente, juez y reintentos). `contexto` es
    el contexto precalculado (se calcula aqui si no se pasa); sin LLM, una llamada al modelo
    basta en el caso normal.

    Lanza BudgetExceeded si se alcanza algun tope o no queda saldo; no hay que reintentarla.
    Una peticion claramente ajena a las motos se rechaza antes, sin LLM ni comprobar saldo.
    """
    alcance = clasificar_peticion(text)
    if not alcance.dentro:
        logger.info("Rechazada por alcance sin llamar al modelo: %s", alcance.motivo)
        return RunResult(presupuesto_fuera_de_alcance(), intento, [], None, fuera_de_alcance=True)
    if check_balance:
        check_key_balance()
    agent = build_agent(version)
    if contexto is None:
        contexto = _precompute(text)
    trace_id = tracing.new_trace_id()
    handler = tracing.create_handler(trace_id)
    guard = RunGuard()
    callbacks = [guard] + ([shared] if shared else []) + ([handler] if handler else [])
    config = {"callbacks": callbacks, "recursion_limit": get_settings().max_steps}
    content = _first_message(contexto, text, feedback, borrador_anterior)
    payload = {"messages": [{"role": "user", "content": content}]}
    try:
        with _translate_api_errors(), tracing.trace_attributes(version, intento):
            result = agent.invoke(payload, config=config)
    except GraphRecursionError as exc:
        raise BudgetExceeded(
            f"Se alcanzo el tope de pasos ({config['recursion_limit']}) y se detuvo la ejecucion."
        ) from exc
    finally:
        tracing.flush()
        logger.info(
            "Uso: %d llamadas al modelo (%d de cache), %d tokens, %.1f s",
            guard.real_calls,
            guard.cache_hits,
            guard.tokens,
            guard.seconds,
        )
    borrador = result.get("structured_response")
    if borrador is None:
        raise RespuestaIncompleta(
            "El modelo no llego a devolver el borrador (respuesta vacia o cortada por el limite "
            "de tokens)."
        )
    presupuesto = normalizar_borrador(borrador)
    tracing.score(trace_id, "tipo_peticion", presupuesto.tipo_peticion.value)
    tracing.flush()
    return RunResult(
        presupuesto,
        intentos=intento,
        fuentes=presupuesto.fuentes,
        trace_id=trace_id,
        llamadas=guard.real_calls,
        tokens=guard.tokens,
        segundos=guard.seconds,
    )


def _request_limits(max_reintentos: int) -> Limits:
    """Tope de la peticion completa: cada intento mas su llamada al juez."""
    s = get_settings()
    attempts = max_reintentos + 1
    return Limits(
        s.max_steps,
        attempts * (s.max_llm_calls + 1),
        attempts * (s.max_run_seconds + s.request_timeout_s),
        s.max_tokens_per_request,
    )


def _feedback(veredicto: Veredicto) -> list[str]:
    return [f"{f.criterio}: {f.detalle} Correccion: {f.correccion}" for f in veredicto.fallos]


def run_verified(
    text: str,
    version: str = "v1",
    max_reintentos: int = 2,
    judge: Judge | None = None,
    check_balance: bool = True,
) -> VerifiedResult:
    """Ejecuta el agente y lo reintenta con las correcciones del evaluador.

    Si tras `max_reintentos` el borrador sigue sin aprobarse, o se agota el tope de tokens
    de la peticion, sale con estado no_verificado y los fallos en observaciones.
    BudgetExceeded no se reintenta: se propaga. Lo claramente ajeno a las motos se rechaza
    antes de gastar nada (ni agente ni juez) y sale con `fuera_de_alcance`.
    """
    alcance = clasificar_peticion(text)
    if not alcance.dentro:
        logger.info("Rechazada por alcance sin llamar al modelo: %s", alcance.motivo)
        draft = presupuesto_fuera_de_alcance()
        intento = Intento(1, draft, Veredicto(aprobado=True), None)
        return VerifiedResult(draft, [intento], None, fuera_de_alcance=True)
    if check_balance:
        check_key_balance()
    shared = RunGuard(_request_limits(max_reintentos))
    mode = get_settings().judge_mode
    if judge is None and mode != "nunca":
        judge = build_llm_judge(shared)
    contexto = _precompute(text)
    intentos: list[Intento] = []
    feedback: list[str] | None = None
    previous: Presupuesto | None = None
    for numero in range(1, max_reintentos + 2):
        run = run_request(
            text,
            version,
            feedback,
            intento=numero,
            check_balance=False,
            borrador_anterior=previous,
            shared=shared,
            contexto=contexto,
        )
        with _translate_api_errors():
            veredicto = verify(text, run.presupuesto, judge, mode)
        resumen = "; ".join(f"{f.criterio}: {f.detalle}" for f in veredicto.fallos) or None
        tracing.score_evaluation(run.trace_id, veredicto.aprobado, resumen)
        tracing.flush()
        intentos.append(Intento(numero, run.presupuesto, veredicto, run.trace_id))
        if veredicto.aprobado:
            break
        if shared.tokens >= shared.limits.max_tokens_per_run:
            logger.warning("Tope de tokens de la peticion alcanzado: no se reintenta.")
            break
        feedback, previous = _feedback(veredicto), run.presupuesto
    final = intentos[-1]
    presupuesto = final.presupuesto
    if not final.veredicto.aprobado:
        presupuesto = presupuesto.model_copy(
            update={
                "estado": Estado.NO_VERIFICADO,
                "observaciones": [*presupuesto.observaciones, *_unresolved(final.veredicto)],
            }
        )
    logger.info(
        "Uso total: %d llamadas reales al modelo (%d de cache), %d tokens, %.1f s en %d intentos",
        shared.real_calls,
        shared.cache_hits,
        shared.tokens,
        shared.seconds,
        len(intentos),
    )
    return VerifiedResult(
        presupuesto,
        intentos,
        final.trace_id,
        llamadas=shared.real_calls,
        tokens=shared.tokens,
        segundos=shared.seconds,
    )


def _unresolved(veredicto: Veredicto) -> list[str]:
    return [f"Sin verificar, {f.criterio}: {f.detalle}" for f in veredicto.fallos]


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera un borrador de presupuesto verificado.")
    parser.add_argument("peticion", help="Texto de la peticion del cliente")
    parser.add_argument("--version", default="v1", help="Version del agente (por defecto v1)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        result = run_verified(args.peticion, version=args.version)
    except (ConfigError, AgentApiError, BudgetExceeded, RespuestaIncompleta) as exc:
        raise SystemExit(f"Error: {exc}") from exc
    for intento in result.intentos:
        print(f"Intento {intento.numero}:")
        for criterio, estado in estado_por_criterio(intento.veredicto).items():
            print(f"  {criterio} {CRITERIOS[criterio]}: {estado}")
        for fallo in intento.veredicto.fallos:
            print(f"    - {fallo.criterio}: {fallo.detalle} -> {fallo.correccion}")
    logger.info("Traza: %s", result.trace_id or "sin trazas")
    if result.presupuesto.tipo_peticion.value != "fuera_de_alcance":
        guardado = guardar_borrador_fn(result.presupuesto)
        logger.info("Borrador guardado en %s", guardado.ruta_json)
    print(result.presupuesto.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
