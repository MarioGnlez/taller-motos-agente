"""Persistencia de borradores para la revision humana: guardar, listar, leer y decidir."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from taller_agent.config import DRAFTS_DIR
from taller_agent.schemas import Estado, LineaPresupuesto, Presupuesto
from taller_agent.tools import _render_markdown, calcular_total_fn, guardar_borrador_fn

logger = logging.getLogger(__name__)

DECISIONES = (Estado.APROBADO, Estado.EDITADO, Estado.RECHAZADO)
PENDIENTES = (Estado.PENDIENTE_REVISION, Estado.NO_VERIFICADO)


def nombre_moto(marca: str, modelo: str) -> str:
    """Marca y modelo sin repetir la marca cuando el modelo ya la incluye."""
    marca, modelo = marca.strip(), modelo.strip()
    if marca and modelo.lower().startswith(marca.lower()):
        return modelo
    return f"{marca} {modelo}".strip()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write(json_path: Path, presupuesto: Presupuesto, meta: dict) -> None:
    """Escribe el JSON (presupuesto mas meta) y su Markdown con el estado actual."""
    data = presupuesto.model_dump(mode="json") | {"meta": meta}
    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    markdown = _render_markdown(presupuesto)
    decision = meta.get("decision")
    if decision:
        markdown += (
            f"\n## Revision\n- Decision: {decision['estado']}\n- Fecha: {decision['fecha']}\n"
        )
        if decision.get("comentario"):
            markdown += f"- Comentario: {decision['comentario']}\n"
    json_path.with_suffix(".md").write_text(markdown, encoding="utf-8")


def save_draft(presupuesto: Presupuesto, meta: dict, directorio: Path | None = None) -> Path:
    """Guarda el borrador de una peticion con su veredicto y uso; conserva no_verificado."""
    saved = guardar_borrador_fn(presupuesto, directorio)
    _write(saved.ruta_json, presupuesto, {"creado": _now()} | meta)
    return saved.ruta_json


def load_draft(path: Path) -> tuple[Presupuesto, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Presupuesto.model_validate(data), data.get("meta", {})


def list_drafts(directorio: Path | None = None) -> list[dict]:
    """Borradores del mas reciente al mas antiguo, con lo justo para listarlos."""
    folder = directorio or DRAFTS_DIR
    rows = []
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            presupuesto, meta = load_draft(path)
        except (OSError, ValueError):
            logger.warning("Borrador ilegible, se ignora: %s", path)
            continue
        rows.append(
            {
                "nombre": path.name,
                "ruta": path,
                "estado": presupuesto.estado.value,
                "moto": nombre_moto(presupuesto.moto.marca, presupuesto.moto.modelo),
                "tipo": presupuesto.tipo_peticion.value,
                "total": presupuesto.total,
                "demo": bool(meta.get("demo")),
                "fecha": (meta.get("decision") or {}).get("fecha") or meta.get("creado", ""),
            }
        )
    return rows


def apply_decision(
    path: Path,
    decision: Estado,
    comentario: str = "",
    lineas: list[LineaPresupuesto] | None = None,
    observaciones: list[str] | None = None,
) -> Presupuesto:
    """Registra la decision del mecanico; al editar recalcula los totales con calcular_total_fn."""
    if decision not in DECISIONES:
        raise ValueError(f"Decision no valida: {decision}")
    presupuesto, meta = load_draft(path)
    update: dict = {"estado": decision}
    if decision == Estado.EDITADO:
        new_lines = presupuesto.lineas if lineas is None else lineas
        update |= calcular_total_fn(new_lines).model_dump() | {"lineas": new_lines}
        if observaciones is not None:
            update["observaciones"] = observaciones
    presupuesto = presupuesto.model_copy(update=update)
    meta["decision"] = {
        "estado": decision.value,
        "comentario": comentario.strip(),
        "fecha": _now(),
    }
    _write(path, presupuesto, meta)
    logger.info("Borrador %s: %s", path.name, decision.value)
    return presupuesto
