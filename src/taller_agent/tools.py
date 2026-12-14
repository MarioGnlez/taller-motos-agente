"""Herramientas del agente: funciones puras y su version como herramienta de LangChain."""

import csv
import logging
import re
import unicodedata
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path
from uuid import uuid4

from langchain_core.tools import tool

from taller_agent import rag
from taller_agent.config import DATA_DIR, DRAFTS_DIR, LABOR_RATE_EUR, VAT_RATE
from taller_agent.models import CANONICAL, resolve_model
from taller_agent.schemas import (
    BorradorGuardado,
    Estado,
    FragmentoManual,
    LineaPresupuesto,
    Pieza,
    Presupuesto,
    ResultadoCatalogo,
    ResultadoManual,
    ResultadoTiempo,
    Totales,
)

logger = logging.getLogger(__name__)

_CENT = Decimal("0.01")
_UNKNOWN_MODEL = "Modelo no reconocido: {name!r}. Modelos disponibles: " + ", ".join(CANONICAL)


def _words(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in plain if unicodedata.category(c) != "Mn").strip()


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


@cache
def _catalog() -> tuple[Pieza, ...]:
    with (DATA_DIR / "catalogo.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return tuple(
        Pieza(
            ref=row["ref"],
            descripcion=row["descripcion"],
            categoria=row["categoria"],
            modelos_compatibles=row["modelos_compatibles"].split("|"),
            precio_sin_iva=Decimal(row["precio_sin_iva"]),
            stock=int(row["stock"]),
        )
        for row in rows
    )


@cache
def _times() -> tuple[tuple[str, str, Decimal], ...]:
    with (DATA_DIR / "tiempos.csv").open(encoding="utf-8", newline="") as handle:
        return tuple(
            (row["operacion"], row["modelo"], Decimal(row["horas"]))
            for row in csv.DictReader(handle)
        )


@cache
def _catalog_index() -> dict[str, Pieza]:
    return {p.ref: p for p in _catalog()}


def pieza_por_ref(ref: str) -> Pieza | None:
    return _catalog_index().get(ref)


def es_compatible(pieza: Pieza, modelo: str) -> bool:
    return modelo in pieza.modelos_compatibles or pieza.modelos_compatibles == ["todos"]


def buscar_manual_fn(consulta: str, modelo: str | None = None) -> ResultadoManual:
    canonical = None
    if modelo:
        canonical = resolve_model(modelo)
        if canonical is None:
            return ResultadoManual(fragmentos=[], mensaje=_UNKNOWN_MODEL.format(name=modelo))
    results = rag.search(consulta, model=canonical)
    return ResultadoManual(
        fragmentos=[
            FragmentoManual(texto=r.text, fuente=r.source, modelo=r.model, seccion=r.section)
            for r in results
        ]
    )


def consultar_catalogo_fn(
    modelo: str, categoria: str | None = None, texto: str | None = None
) -> ResultadoCatalogo:
    canonical = resolve_model(modelo)
    if canonical is None:
        return ResultadoCatalogo(modelo=None, piezas=[], mensaje=_UNKNOWN_MODEL.format(name=modelo))
    pieces = [p for p in _catalog() if es_compatible(p, canonical)]
    if categoria:
        pieces = [p for p in pieces if _words(p.categoria) == _words(categoria)]
    if texto:
        terms = _words(texto).split()
        pieces = [p for p in pieces if all(t in _words(f"{p.ref} {p.descripcion}") for t in terms)]
    message = "" if pieces else f"No hay piezas para {canonical} con esos filtros."
    return ResultadoCatalogo(modelo=canonical, piezas=pieces, mensaje=message)


def consultar_tiempos_fn(operacion: str, modelo: str) -> ResultadoTiempo:
    canonical = resolve_model(modelo)
    if canonical is None:
        return ResultadoTiempo(
            operacion=operacion,
            modelo=None,
            horas=None,
            mensaje=_UNKNOWN_MODEL.format(name=modelo),
        )
    wanted = _words(operacion)
    rows = [r for r in _times() if _words(r[0]) == wanted]
    if not rows:
        rows = [r for r in _times() if wanted and wanted in _words(r[0])]
        if len({r[0] for r in rows}) != 1:
            rows = []
    if not rows:
        return ResultadoTiempo(
            operacion=operacion,
            modelo=canonical,
            horas=None,
            mensaje="Operacion no incluida en la tabla de tiempos: se presupuesta tras revision.",
        )
    specific = [r for r in rows if r[1] == canonical]
    name, _, hours = specific[0] if specific else next(r for r in rows if r[1] == "generico")
    return ResultadoTiempo(operacion=name, modelo=canonical, horas=hours, especifico=bool(specific))


def importe_linea(linea: LineaPresupuesto) -> Decimal:
    return _money(linea.cantidad * linea.precio_unitario + linea.horas * LABOR_RATE_EUR)


def calcular_total_fn(lineas: list[LineaPresupuesto]) -> Totales:
    subtotal = sum((importe_linea(linea) for linea in lineas), Decimal("0"))
    iva = _money(subtotal * VAT_RATE)
    return Totales(subtotal=subtotal, iva=iva, total=subtotal + iva)


def _render_markdown(p: Presupuesto) -> str:
    moto = p.moto
    detalles = [f"{moto.marca} {moto.modelo}"]
    if moto.anio:
        detalles.append(str(moto.anio))
    if moto.km is not None:
        detalles.append(f"{moto.km} km")
    out = [
        "# Borrador de presupuesto",
        "",
        f"- Estado: {p.estado.value}",
        f"- Cliente: {p.cliente or 'sin indicar'}",
        f"- Moto: {', '.join(detalles)}",
        f"- Tipo de peticion: {p.tipo_peticion.value}",
        f"- Requiere revision presencial: {'si' if p.requiere_revision_presencial else 'no'}",
        "",
        "| Concepto | Ref | Cant. | Precio unit. | Horas | Importe |",
        "|---|---|---|---|---|---|",
    ]
    for line in p.lineas:
        out.append(
            f"| {line.descripcion} | {line.ref or '-'} | {line.cantidad} | "
            f"{line.precio_unitario} | {line.horas} | {importe_linea(line)} |"
        )
    out += [
        "",
        f"Subtotal: {p.subtotal} EUR",
        f"IVA ({VAT_RATE * 100:.0f} %): {p.iva} EUR",
        f"Total: {p.total} EUR",
    ]
    if p.observaciones:
        out += ["", "## Observaciones", *(f"- {o}" for o in p.observaciones)]
    if p.fuentes:
        out += ["", "## Fuentes", *(f"- {f}" for f in p.fuentes)]
    return "\n".join(out) + "\n"


def guardar_borrador_fn(
    presupuesto: Presupuesto, directorio: Path | None = None
) -> BorradorGuardado:
    folder = directorio or DRAFTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    slug = re.sub(r"[^a-z0-9]+", "-", _words(presupuesto.moto.modelo)).strip("-") or "moto"
    base = f"{now:%Y%m%d-%H%M%S-%f}-{uuid4().hex[:6]}_{slug}"
    draft = presupuesto.model_copy(update={"estado": Estado.PENDIENTE_REVISION})
    json_path = folder / f"{base}.json"
    md_path = folder / f"{base}.md"
    json_path.write_text(draft.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown(draft), encoding="utf-8")
    logger.info("Borrador guardado en %s", json_path)
    return BorradorGuardado(ruta_json=json_path, ruta_markdown=md_path, creado=now)


@tool
def buscar_manual(consulta: str, modelo: str | None = None) -> dict:
    """Busca en el manual del taller y en las politicas los fragmentos mas relevantes.

    Usala para saber que operaciones tocan a un kilometraje, que revisar ante un sintoma
    o que dicen las politicas (garantia, descuentos, trabajos que no se hacen).
    consulta: texto libre, por ejemplo "revision 20000 km" o "frenos que chirrian".
    modelo: modelo de moto (opcional, admite "mt07" o "Yamaha MT-07"). Si se indica,
    se devuelven tambien los fragmentos generales.
    """
    return buscar_manual_fn(consulta, modelo).model_dump(mode="json")


@tool
def consultar_catalogo(modelo: str, categoria: str | None = None, texto: str | None = None) -> dict:
    """Lista las piezas del catalogo compatibles con un modelo, con precio sin IVA y stock.

    modelo: modelo de moto (admite variantes como "mt07" o "yamaha mt 07").
    categoria: opcional (aceite, filtros, frenos, transmision, encendido, neumaticos,
    electrico, refrigeracion, consumibles).
    texto: opcional, palabras que debe contener la descripcion o la referencia.
    Las piezas con stock 0 existen pero no estan disponibles: avisa de ello en el presupuesto.
    """
    return consultar_catalogo_fn(modelo, categoria, texto).model_dump(mode="json")


@tool
def consultar_tiempos(operacion: str, modelo: str) -> dict:
    """Devuelve las horas de mano de obra de una operacion para un modelo.

    Usa el tiempo especifico del modelo si existe y, si no, el generico. Si la operacion
    no esta en la tabla, horas es null y hay que marcar el presupuesto para revision.
    operacion: nombre de la operacion, por ejemplo "cambio de pastillas delanteras".
    """
    return consultar_tiempos_fn(operacion, modelo).model_dump(mode="json")


@tool
def calcular_total(lineas: list[LineaPresupuesto]) -> dict:
    """Calcula subtotal, IVA y total de un presupuesto. Nunca hagas las cuentas tu mismo.

    Cada linea es una pieza (cantidad y precio_unitario sin IVA) o una operacion
    (horas de mano de obra; se multiplican por la tarifa del taller).
    """
    return calcular_total_fn(lineas).model_dump(mode="json")


@tool
def guardar_borrador(presupuesto: Presupuesto) -> dict:
    """Guarda el borrador del presupuesto para que lo revise un mecanico.

    Se guarda siempre con estado pendiente_revision. No se envia nada al cliente.
    """
    return guardar_borrador_fn(presupuesto).model_dump(mode="json")


TOOLS = [buscar_manual, consultar_catalogo, consultar_tiempos, calcular_total, guardar_borrador]
