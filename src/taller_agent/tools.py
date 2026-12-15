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
    DatosPeticion,
    Estado,
    FragmentoManual,
    IntervaloMantenimiento,
    LineaPresupuesto,
    Pieza,
    PiezaPedida,
    Presupuesto,
    ResultadoAlternativas,
    ResultadoArmado,
    ResultadoCatalogo,
    ResultadoManual,
    ResultadoTiempo,
    Totales,
)

logger = logging.getLogger(__name__)

_CENT = Decimal("0.01")
_BRANDS = {name.partition(" ")[0].lower(): name.partition(" ")[0] for name in CANONICAL}
_KM = re.compile(r"(?:(\d+)\s*mil|(\d{1,3}(?:\.\d{3})+|\d+))\s*(?:km|kms|kilometros)\b(?!/)")
_YEAR = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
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


def separar_lineas(
    lineas: list[LineaPresupuesto],
) -> tuple[list[tuple[LineaPresupuesto, Decimal]], list[tuple[LineaPresupuesto, Decimal]]]:
    """Reparte las lineas en piezas y mano de obra con su importe, solo para mostrarlas.

    Una linea con horas va a mano de obra; una con ref o precio (o sin horas) va a piezas;
    la que tiene ambas sale en las dos. calcular_total_fn no cambia.
    """
    piezas, operaciones = [], []
    for line in lineas:
        if line.ref or line.precio_unitario or not line.horas:
            piezas.append((line, _money(line.cantidad * line.precio_unitario)))
        if line.horas:
            operaciones.append((line, _money(line.horas * LABOR_RATE_EUR)))
    return piezas, operaciones


def suma_importes(filas: list[tuple[LineaPresupuesto, Decimal]]) -> Decimal:
    return sum((importe for _, importe in filas), Decimal("0"))


def calcular_total_fn(lineas: list[LineaPresupuesto]) -> Totales:
    subtotal = sum((importe_linea(linea) for linea in lineas), Decimal("0"))
    iva = _money(subtotal * VAT_RATE)
    return Totales(subtotal=subtotal, iva=iva, total=subtotal + iva)


def extraer_datos_peticion_fn(texto: str) -> DatosPeticion:
    plain = _words(texto)
    canonical = resolve_model(texto)
    brand = canonical.partition(" ")[0] if canonical else None
    if brand is None:
        brand = next((b for key, b in _BRANDS.items() if re.search(rf"\b{key}\b", plain)), None)
    km = None
    match = _KM.search(plain)
    if match:
        thousands, digits = match.groups()
        km = int(thousands) * 1000 if thousands else int(digits.replace(".", ""))
        plain = plain[: match.start()] + " " + plain[match.end() :]
    year = _YEAR.search(plain)
    return DatosPeticion(
        marca=brand,
        modelo=canonical.partition(" ")[2] if canonical else None,
        modelo_canonico=canonical,
        anio=int(year.group(1)) if year else None,
        km=km,
    )


def _parse_interval(text: str) -> tuple[list[str], list[str], list[str]]:
    sections: dict[str, list[str]] = {"ops": [], "no": [], "notas": []}
    current = "notas"
    for line in text.splitlines():
        line = line.strip()
        if line == "Operaciones:":
            current = "ops"
        elif line == "No hace falta:":
            current = "no"
        elif line.startswith("- "):
            sections[current].append(line[2:])
        elif line and not line.startswith("Aplica"):
            sections["notas"].append(line)
    return sections["ops"], sections["no"], sections["notas"]


def intervalo_mantenimiento_fn(modelo: str, km: int) -> IntervaloMantenimiento:
    canonical = resolve_model(modelo)
    if canonical is None:
        return IntervaloMantenimiento(
            modelo=modelo, km=km, intervalo=None, mensaje=_UNKNOWN_MODEL.format(name=modelo)
        )
    chunk = rag.interval_chunk(canonical, km)
    if chunk is None:
        return IntervaloMantenimiento(
            modelo=canonical,
            km=km,
            intervalo=None,
            mensaje=f"Ningun intervalo del manual cubre {km} km: revision presencial.",
        )
    operaciones, no_necesarias, notas = _parse_interval(chunk.text)
    return IntervaloMantenimiento(
        modelo=canonical,
        km=km,
        intervalo=chunk.section.rpartition(" > ")[2],
        operaciones=operaciones,
        no_necesarias=no_necesarias,
        notas=notas,
        fuente=f"{chunk.source}#{chunk.section}",
    )


def alternativas_pieza_fn(ref: str, modelo: str) -> ResultadoAlternativas:
    canonical = resolve_model(modelo)
    original = pieza_por_ref(ref)
    if canonical is None or original is None:
        return ResultadoAlternativas(
            ref=ref,
            modelo=canonical,
            alternativas=[],
            mensaje=_UNKNOWN_MODEL.format(name=modelo) if canonical is None else "Ref inexistente.",
        )
    # La familia de la ref no basta: FRE-PAS mezcla pastillas delanteras y traseras.
    family = ref.rpartition("-")[0]
    kind = _words(original.descripcion).split()[:2]
    found = [
        p
        for p in _catalog()
        if p.ref != ref
        and p.ref.startswith(family + "-")
        and p.stock > 0
        and _words(p.descripcion).split()[:2] == kind
        and es_compatible(p, canonical)
    ]
    message = "" if found else f"No hay alternativas con stock de {ref} para {canonical}."
    return ResultadoAlternativas(ref=ref, modelo=canonical, alternativas=found, mensaje=message)


def aviso_stock(pieza: Pieza, cantidad: int, modelo: str) -> str:
    alts = [a.ref for a in alternativas_pieza_fn(pieza.ref, modelo).alternativas]
    suggestion = f" Alternativas con stock: {', '.join(alts)}." if alts else ""
    return (
        f"Aviso de stock: {pieza.ref} ({pieza.descripcion}) tiene stock {pieza.stock} y se "
        f"piden {cantidad}.{suggestion}"
    )


def armar_presupuesto_fn(
    modelo: str, operaciones: list[str], piezas: list[PiezaPedida]
) -> ResultadoArmado:
    canonical = resolve_model(modelo)
    if canonical is None:
        return ResultadoArmado(
            modelo=None,
            lineas=[],
            totales=calcular_total_fn([]),
            observaciones=[_UNKNOWN_MODEL.format(name=modelo)],
        )
    lines: list[LineaPresupuesto] = []
    notes: list[str] = []
    for operation in operaciones:
        time = consultar_tiempos_fn(operation, canonical)
        if time.horas is None:
            notes.append(
                f"Operacion {operation!r} no incluida en tiempos.csv: se presupuesta tras revision."
            )
        else:
            lines.append(LineaPresupuesto(descripcion=time.operacion, horas=time.horas))
    for wanted in piezas:
        part = pieza_por_ref(wanted.ref)
        if part is None or not es_compatible(part, canonical):
            reason = "no existe" if part is None else f"no es compatible con {canonical}"
            notes.append(f"La referencia {wanted.ref} {reason}: no se incluye.")
            continue
        lines.append(
            LineaPresupuesto(
                descripcion=part.descripcion,
                ref=part.ref,
                cantidad=wanted.cantidad,
                precio_unitario=part.precio_sin_iva,
            )
        )
        if part.stock < wanted.cantidad:
            notes.append(aviso_stock(part, wanted.cantidad, canonical))
    return ResultadoArmado(
        modelo=canonical, lineas=lines, totales=calcular_total_fn(lines), observaciones=notes
    )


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
    ]
    piezas, operaciones = separar_lineas(p.lineas)
    if piezas:
        out += [
            "",
            "## Piezas",
            "",
            "| Ref | Descripcion | Cant. | Precio unit. | Importe |",
            "|---|---|---|---|---|",
        ]
        out += [
            f"| {line.ref or '-'} | {line.descripcion} | {line.cantidad} | "
            f"{line.precio_unitario} | {importe} |"
            for line, importe in piezas
        ]
    if operaciones:
        out += [
            "",
            "## Mano de obra",
            "",
            "| Operacion | Horas | Tarifa/h | Importe |",
            "|---|---|---|---|",
        ]
        out += [
            f"| {line.descripcion} | {line.horas} | {LABOR_RATE_EUR} EUR | {importe} |"
            for line, importe in operaciones
        ]
    out += [
        "",
        f"Subtotal piezas: {suma_importes(piezas)} EUR",
        f"Subtotal mano de obra: {suma_importes(operaciones)} EUR",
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
def extraer_datos_peticion(texto: str) -> dict:
    """Extrae marca, modelo, anio y kilometraje del texto libre del cliente. Usala primero.

    Lo que no aparece en el texto se devuelve como null: no lo inventes, anotalo en
    observaciones. modelo_canonico es el nombre que aceptan el resto de herramientas.
    """
    return extraer_datos_peticion_fn(texto).model_dump(mode="json")


@tool
def intervalo_mantenimiento(modelo: str, km: int) -> dict:
    """Devuelve el intervalo de mantenimiento del manual que corresponde a esos km.

    Da las operaciones a hacer (nombres exactos de tiempos.csv), las que no hacen falta, las
    notas y la fuente para `fuentes`. Para una revision o mantenimiento por kilometraje usala
    en lugar de buscar_manual: es exacta y no necesita busqueda semantica.
    """
    return intervalo_mantenimiento_fn(modelo, km).model_dump(mode="json")


@tool
def buscar_alternativas(ref: str, modelo: str) -> dict:
    """Lista piezas de la misma familia que `ref`, compatibles con el modelo y con stock.

    Usala solo si una pieza no tiene stock y necesitas ofrecer otra; armar_presupuesto ya
    sugiere alternativas en sus observaciones.
    """
    return alternativas_pieza_fn(ref, modelo).model_dump(mode="json")


@tool
def armar_presupuesto(modelo: str, operaciones: list[str], piezas: list[PiezaPedida]) -> dict:
    """Construye las lineas del presupuesto con precios del catalogo y horas de tiempos.csv.

    operaciones: nombres de operacion (por ejemplo los de intervalo_mantenimiento).
    piezas: referencias del catalogo con su cantidad. Devuelve las lineas, los totales y las
    observaciones (operaciones sin tiempo, referencias invalidas, avisos de stock). Copia las
    lineas, los totales y las observaciones tal cual: no escribas precios ni horas a mano y no
    hace falta llamar a consultar_tiempos ni a calcular_total.
    """
    return armar_presupuesto_fn(modelo, operaciones, piezas).model_dump(mode="json")


@tool
def buscar_manual(consulta: str, modelo: str | None = None) -> dict:
    """Busca en el manual del taller y en las politicas los fragmentos mas relevantes.

    Usala para saber que revisar ante un sintoma o que dicen las politicas. Para operaciones
    por kilometraje usa intervalo_mantenimiento (garantia, descuentos, trabajos que no se hacen).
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
    Usala solo para elegir referencias (por sintoma o pedido de pieza); el precio lo pone
    armar_presupuesto.
    """
    return consultar_catalogo_fn(modelo, categoria, texto).model_dump(mode="json")


@tool
def consultar_tiempos(operacion: str, modelo: str) -> dict:
    """Devuelve las horas de mano de obra de una operacion para un modelo.

    Usa el tiempo especifico del modelo si existe y, si no, el generico. Si la operacion
    no esta en la tabla, horas es null y hay que marcar el presupuesto para revision.
    operacion: nombre de la operacion, por ejemplo "cambio de pastillas delanteras".
    Solo para consultas sueltas: armar_presupuesto ya aplica estas horas a sus lineas.
    """
    return consultar_tiempos_fn(operacion, modelo).model_dump(mode="json")


@tool
def calcular_total(lineas: list[LineaPresupuesto]) -> dict:
    """Calcula subtotal, IVA y total de un presupuesto. Nunca hagas las cuentas tu mismo.

    Solo si cambias las lineas que devolvio armar_presupuesto, que ya trae los totales.

    Cada linea es una pieza (cantidad y precio_unitario sin IVA) o una operacion
    (horas de mano de obra; se multiplican por la tarifa del taller).
    """
    return calcular_total_fn(lineas).model_dump(mode="json")


TOOLS = [
    extraer_datos_peticion,
    intervalo_mantenimiento,
    buscar_manual,
    consultar_catalogo,
    consultar_tiempos,
    buscar_alternativas,
    armar_presupuesto,
    calcular_total,
]
