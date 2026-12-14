"""Integracion con Langfuse: handler de LangChain, etiquetas de la traza y puntuaciones."""

import logging
from contextlib import AbstractContextManager, nullcontext
from functools import cache

from langfuse import Langfuse, propagate_attributes
from langfuse.langchain import CallbackHandler

from taller_agent.config import get_settings

logger = logging.getLogger(__name__)


@cache
def get_langfuse() -> Langfuse | None:
    """Cliente de Langfuse, o None si faltan las claves."""
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        logger.warning("Faltan las claves de Langfuse: el agente funciona sin trazas.")
        return None
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        host=settings.langfuse_host or None,
    )


def new_trace_id() -> str | None:
    """Id de traza elegido por nosotros para poder puntuarla despues; None sin Langfuse."""
    client = get_langfuse()
    return client.create_trace_id() if client else None


def create_handler(trace_id: str | None = None) -> CallbackHandler | None:
    """Handler de LangChain para Langfuse, o None si no hay claves."""
    client = get_langfuse()
    if client is None:
        return None
    context = {"trace_id": trace_id} if trace_id else None
    return CallbackHandler(public_key=get_settings().langfuse_public_key, trace_context=context)


def trace_attributes(
    version: str, intento: int = 1, tipo_peticion: str | None = None
) -> AbstractContextManager:
    """Contexto que etiqueta las trazas creadas dentro con version, intento y tipo.

    `version` va como atributo propio de la traza para poder agrupar por version del
    agente. El tipo de peticion solo se conoce al final de la ejecucion, asi que se
    anade aqui solo si el llamante ya lo sabe; si no, se registra como puntuacion.
    """
    if get_langfuse() is None:
        return nullcontext()
    tags = [f"version:{version}", f"intento:{intento}"]
    metadata = {"version": version, "intento": str(intento)}
    if tipo_peticion:
        tags.append(f"tipo_peticion:{tipo_peticion}")
        metadata["tipo_peticion"] = tipo_peticion
    return propagate_attributes(version=version, tags=tags, metadata=metadata)


def case_attributes(caso_id: str) -> AbstractContextManager:
    """Contexto que etiqueta con el id del caso de evaluacion las trazas creadas dentro."""
    if get_langfuse() is None:
        return nullcontext()
    return propagate_attributes(tags=[f"caso:{caso_id}"], metadata={"caso": caso_id})


def score(
    trace_id: str | None,
    name: str,
    value: float | str,
    comment: str | None = None,
) -> None:
    """Registra una puntuacion sobre una traza. No hace nada sin Langfuse o sin id."""
    client = get_langfuse()
    if client is None or trace_id is None:
        return
    data_type = "CATEGORICAL" if isinstance(value, str) else "NUMERIC"
    client.create_score(
        name=name, value=value, trace_id=trace_id, data_type=data_type, comment=comment
    )


def score_evaluation(trace_id: str | None, aprobado: bool, detalle: str | None = None) -> None:
    """Resultado del evaluador: 1 si aprueba, 0 si no."""
    score(trace_id, "evaluador", 1.0 if aprobado else 0.0, detalle)


def score_human_decision(
    trace_id: str | None, decision: str, comentario: str | None = None
) -> None:
    """Decision del mecanico: aprobado, editado o rechazado."""
    score(trace_id, "decision_humana", decision, comentario)


def flush() -> None:
    """Envia las trazas pendientes; necesario en procesos cortos como el CLI."""
    client = get_langfuse()
    if client is not None:
        client.flush()
