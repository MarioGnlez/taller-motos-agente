"""Contexto precalculado sin LLM: el codigo resuelve lo determinista antes de llamar al agente.

Con el contexto en el primer mensaje, el agente normalmente responde en una sola llamada al
modelo. Las herramientas quedan para lo que falte (sintoma ambiguo, datos incompletos).
"""

import logging
import math
import re
from dataclasses import dataclass

from taller_agent import rag
from taller_agent.models import resolve_model
from taller_agent.schemas import (
    DatosPeticion,
    Estado,
    Pieza,
    PiezaPedida,
    Presupuesto,
    ResultadoArmado,
)
from taller_agent.tools import (
    _words,
    armar_presupuesto_fn,
    aviso_stock,
    buscar_manual_fn,
    calcular_total_fn,
    consultar_catalogo_fn,
    consultar_tiempos_fn,
    es_compatible,
    extraer_datos_peticion_fn,
    intervalo_mantenimiento_fn,
    pieza_por_ref,
)

logger = logging.getLogger(__name__)

FRAGMENT_CHARS = 600
MANUAL_FRAGMENTS = 3

_MAINTENANCE = re.compile(r"revision|mantenimiento|puesta a punto|servicio de|toca (?:el|la|ya)")
# Un sintoma concreto da la operacion de referencia de guia_sintomas.md; el resto de palabras
# solo avisan de que hay una averia (y de que hace falta el manual o el juez).
_SYMPTOM_OPS = (
    (re.compile(r"fren\w*.*(chirri|chirid|rechin|silb|ruido)|(chirri|chirid|rechin).*fren"),
     "revision de frenos"),
    (re.compile(r"ralenti"), "diagnostico de ralenti"),
    (re.compile(r"(cadena|transmision).*(ruido|chasquid|golpe|traquet)|(ruido|chasquid).*cadena"),
     "diagnostico de ruido de transmision"),
    (re.compile(r"no (?:me )?arranca|no arranque|motor de arranque|arranca (?:mal|con dificultad)"),
     "diagnostico de arranque"),
    (re.compile(r"vibra"), "diagnostico de vibraciones"),
    (re.compile(r"(pierde|perdida de|falta de|poca) (fuerza|potencia)"),
     "diagnostico de perdida de potencia"),
)  # fmt: skip
_SYMPTOM_WORDS = re.compile(
    r"ruido|chirri|chirid|tiembla|vibra|se apaga|se queda|va rara|va raro|raro|rara|falla|averi"
    r"|problema|humo|calienta|fuga|golpeteo|chasquid|no (?:me )?arranca|ralenti|pierde|clic"
)
# "averia", "problema" o "me falla algo" avisan de un fallo pero no son un sintoma concreto.
_VAGUE_SYMPTOM = re.compile(r"averi|problema|falla|va rara|va raro|\braro\b|\brara\b")
# Pieza o sistema de la moto: con un verbo de cambio o arreglo (o solo) es un motivo claro.
_SYSTEMS = re.compile(
    r"\b(fren\w*|pastill\w*|disco\w*|aceite|cadena|neumatic\w*|cubierta\w*|bateria|luz|luces"
    r"|faro|piloto|intermitente\w*|embrague|bujia\w*|filtro\w*|correa|amortigu\w*|suspension"
    r"|escape|manillar|rueda\w*|llanta\w*|pinon|variador|radiador|refrigerante)\b"
)
# (patron en el texto, texto de busqueda en el catalogo). Lo especifico va antes.
_PIECE_REQUESTS = (
    (re.compile(r"pastillas?.*traser|traser\w*.*pastillas?"), "pastillas traseras"),
    (re.compile(r"pastillas?"), "pastillas delanteras"),
    (re.compile(r"disco.*traser|traser\w*.*disco"), "disco trasero"),
    (re.compile(r"\bdiscos?\b"), "disco delantero"),
    (re.compile(r"filtro de aire"), "filtro de aire"),
    (re.compile(r"filtro de aceite"), "filtro de aceite"),
    (re.compile(r"bujias?"), "bujia"),
    (re.compile(r"correa"), "correa de transmision"),
    (re.compile(r"rodillos"), "rodillos del variador"),
    (re.compile(r"kit de cadena|kit de arrastre"), "kit de cadena"),
    (re.compile(r"neumatico.*traser|traser\w*.*neumatico"), "neumatico trasero"),
    (re.compile(r"neumaticos?|cubierta"), "neumatico delantero"),
    (re.compile(r"liquido de frenos"), "liquido de frenos"),
    (re.compile(r"aceite"), "aceite motor"),
)  # fmt: skip
# Pieza que acompana a cada operacion de mantenimiento (busqueda en el catalogo del modelo).
_OP_PARTS = {
    "cambio de aceite y filtro": "filtro de aceite",
    "cambio de filtro de aire": "filtro de aire",
    "cambio de bujias": "bujia",
    "cambio de liquido de frenos": "liquido de frenos",
    "cambio de correa de transmision": "correa de transmision",
    "cambio de rodillos del variador": "rodillos del variador",
    "cambio de kit de cadena": "kit de cadena",
    "cambio de aceite de transmision final": "aceite de transmision final",
    "cambio de pastillas delanteras": "pastillas delanteras",
    "cambio de pastillas traseras": "pastillas traseras",
    "cambio de liquido de horquilla": "aceite de horquilla",
}
_OIL_LITERS = re.compile(r"Aceite de motor:\s*(\d+(?:[.,]\d+)?)\s*L")
_BIG_CAN_LITERS = 4


@dataclass(frozen=True)
class Analisis:
    """Lectura por reglas de la peticion: sin LLM ni consultas costosas."""

    tipo: str  # mantenimiento, averia, combinada, consulta_pieza u otro
    datos: DatosPeticion
    sintoma: bool
    operacion_sintoma: str | None
    piezas: tuple[str, ...]
    sistemas: tuple[str, ...] = ()
    motivo_claro: bool = False

    @property
    def completo(self) -> bool:
        return self.datos.modelo_canonico is not None and (
            self.tipo == "consulta_pieza" or self.datos.km is not None
        )


def analizar(texto: str) -> Analisis:
    plain = _words(texto)
    datos = extraer_datos_peticion_fn(texto)
    op = next((o for pattern, o in _SYMPTOM_OPS if pattern.search(plain)), None)
    sintoma = op is not None or bool(_SYMPTOM_WORDS.search(plain))
    piezas: list[str] = []
    rest = plain
    for pattern, query in _PIECE_REQUESTS:
        if match := pattern.search(rest):
            piezas.append(query)
            rest = rest[: match.start()] + " " + rest[match.end() :]
    maint = bool(_MAINTENANCE.search(plain)) or (datos.km is not None and not piezas)
    if maint and sintoma:
        tipo = "combinada"
    elif sintoma:
        tipo = "averia"
    elif maint:
        tipo = "mantenimiento"
    elif piezas:
        tipo = "consulta_pieza"
    else:
        tipo = "otro"
    sistemas = tuple(dict.fromkeys(m.group(0) for m in _SYSTEMS.finditer(plain)))
    concreto = op is not None or bool(_SYMPTOM_WORDS.search(_VAGUE_SYMPTOM.sub(" ", plain)))
    motivo_claro = concreto or maint or bool(piezas) or bool(sistemas)
    return Analisis(tipo, datos, sintoma, op, tuple(piezas), sistemas, motivo_claro)


def _first_part(model: str, query: str) -> Pieza | None:
    found = consultar_catalogo_fn(model, texto=query).piezas
    return found[0] if found else None


def _oil(model: str) -> PiezaPedida | None:
    """Aceite de motor segun los litros del manual: un bidon de 4 L o botellas de 1 L."""
    data = rag.general_data(model)
    match = _OIL_LITERS.search(data or "")
    if not match:
        return None
    liters = float(match.group(1).replace(",", "."))
    oils = consultar_catalogo_fn(model, categoria="aceite", texto="aceite motor").piezas
    can = next((p for p in oils if "4 L" in p.descripcion), None)
    if can and liters <= _BIG_CAN_LITERS:
        return PiezaPedida(ref=can.ref, cantidad=1)
    bottle = next((p for p in oils if "1 L" in p.descripcion), None)
    return PiezaPedida(ref=bottle.ref, cantidad=math.ceil(liters)) if bottle else None


def _parts_for(model: str, operations: list[str]) -> list[PiezaPedida]:
    wanted: dict[str, int] = {}
    for op in operations:
        if query := _OP_PARTS.get(op):
            if part := _first_part(model, query):
                wanted.setdefault(part.ref, 1)
        if op == "cambio de aceite y filtro" and (oil := _oil(model)):
            wanted.setdefault(oil.ref, oil.cantidad)
    return [PiezaPedida(ref=ref, cantidad=qty) for ref, qty in wanted.items()]


def _maintenance(model: str, km: int) -> tuple[list[str], list[str]]:
    """Lineas de contexto del intervalo aplicable y sus operaciones."""
    interval = intervalo_mantenimiento_fn(model, km)
    if not interval.operaciones:
        return [interval.mensaje or "El manual no da operaciones para esos km."], []
    lines = [
        f"Intervalo del manual: {interval.intervalo} (fuente {interval.fuente}).",
        "Operaciones obligatorias: " + "; ".join(interval.operaciones) + ".",
    ]
    if interval.no_necesarias:
        lines.append("No hacen falta: " + "; ".join(interval.no_necesarias) + ".")
    if interval.notas:
        lines.append("Notas: " + " ".join(interval.notas))
    return lines, interval.operaciones


def _dump_armado(armado: ResultadoArmado) -> list[str]:
    out = ["Propuesta calculada por codigo (precios, horas y totales reales):"]
    out.extend(f"- {line.model_dump_json(exclude_defaults=True)}" for line in armado.lineas)
    t = armado.totales
    out.append(f"Totales: subtotal {t.subtotal}, iva {t.iva}, total {t.total}.")
    out.extend(f"Observacion de la propuesta: {note}" for note in armado.observaciones)
    return out


def _fragments(texto: str, model: str | None, skip_intervals: bool) -> list[str]:
    out = []
    for f in buscar_manual_fn(texto, model).fragmentos:
        if skip_intervals and f.seccion.startswith("Mantenimiento por kilometraje"):
            continue
        out.append(f"[{f.fuente}#{f.seccion}]\n{f.texto[:FRAGMENT_CHARS]}")
    return out[:MANUAL_FRAGMENTS]


def _piece_lines(model: str, queries: tuple[str, ...]) -> tuple[list[str], list[PiezaPedida]]:
    """Piezas candidatas por tipo; las que tienen un unico candidato se proponen tal cual."""
    out: list[str] = []
    unique: list[PiezaPedida] = []
    for query in queries:
        found = consultar_catalogo_fn(model, texto=query).piezas
        if not found:
            out.append(f"Catalogo: no hay piezas de tipo '{query}' para {model}.")
        out.extend(f"Pieza candidata ({query}): {p.model_dump_json()}" for p in found)
        if len(found) == 1:
            unique.append(PiezaPedida(ref=found[0].ref))
    return out, unique


def construir_contexto(texto: str) -> str:
    """Texto con todo lo que el codigo puede resolver de la peticion, para el agente."""
    a = analizar(texto)
    d = a.datos
    model = d.modelo_canonico
    out = [
        f"Tipo de peticion deducido por reglas: {a.tipo}.",
        f"Datos extraidos: marca={d.marca}, modelo={model}, anio={d.anio}, km={d.km} "
        "(None significa que falta).",
    ]
    ops: list[str] = []
    extra_parts: list[PiezaPedida] = []
    if model is None:
        out.append("El modelo no esta en el catalogo del taller o no se ha indicado.")
    else:
        if a.tipo in ("mantenimiento", "combinada"):
            if d.km is None:
                out.append("Falta el kilometraje: no se puede aplicar el intervalo del manual.")
            else:
                lines, ops = _maintenance(model, d.km)
                out.extend(lines)
        symptom_op = a.operacion_sintoma
        if symptom_op and consultar_tiempos_fn(symptom_op, model).horas is not None:
            out.append(f"Operacion de referencia del sintoma: {symptom_op}.")
            ops.append(symptom_op)
        ops = list(dict.fromkeys(ops))
        if a.piezas and a.tipo in ("consulta_pieza", "averia", "combinada"):
            lines, unique = _piece_lines(model, a.piezas)
            out.extend(lines)
            if a.tipo == "consulta_pieza":
                extra_parts = unique
        parts = [*_parts_for(model, ops), *extra_parts]
        if ops or parts:
            out.extend(_dump_armado(armar_presupuesto_fn(model, ops, parts)))
    if a.tipo in ("averia", "combinada", "otro") or model is None:
        out.extend(_fragments(texto, model, skip_intervals=bool(ops)))
    return "\n".join(out)


def _limpiar_identidad(p: Presupuesto) -> Presupuesto:
    """Quita la marca repetida en el modelo ("Yamaha" + "Yamaha MT-07") y el cliente "None"."""
    marca, modelo = p.moto.marca.strip(), p.moto.modelo.strip()
    if marca and modelo.lower().startswith(marca.lower() + " "):
        modelo = modelo[len(marca) :].strip()
    cliente = p.cliente
    if cliente is not None and cliente.strip().lower() in ("", "none", "null", "n/a"):
        cliente = None
    if (marca, modelo, cliente) == (p.moto.marca, p.moto.modelo, p.cliente):
        return p
    return p.model_copy(
        update={
            "moto": p.moto.model_copy(update={"marca": marca, "modelo": modelo}),
            "cliente": cliente,
        }
    )


def normalizar_borrador(p: Presupuesto) -> Presupuesto:
    """Corrige en codigo lo mecanico del borrador: precios, horas, totales y avisos de stock.

    Son los mismos datos que comprueban C1 a C3 y C6; hacerlo aqui evita reintentos (cada uno
    cuesta una peticion al modelo). Lo que no es mecanico (operaciones elegidas, diagnostico)
    no se toca.
    """
    p = _limpiar_identidad(p)
    model = resolve_model(f"{p.moto.marca} {p.moto.modelo}") or resolve_model(p.moto.modelo)
    if model is None:
        return p
    changes: list[str] = []
    lines = []
    notes = list(p.observaciones)
    for line in p.lineas:
        part = pieza_por_ref(line.ref) if line.ref else None
        if part and es_compatible(part, model):
            if line.precio_unitario != part.precio_sin_iva:
                line = line.model_copy(update={"precio_unitario": part.precio_sin_iva})
                changes.append(f"precio de {part.ref}")
            joined = " ".join(notes).lower()
            if part.stock < line.cantidad and part.ref.lower() not in joined:
                notes.append(aviso_stock(part, line.cantidad, model))
                changes.append(f"aviso de stock de {part.ref}")
        elif not line.ref and line.horas:
            time = consultar_tiempos_fn(line.descripcion, model)
            if time.horas is not None and time.horas != line.horas:
                line = line.model_copy(update={"horas": time.horas})
                changes.append(f"horas de {time.operacion}")
        lines.append(line)
    totals = calcular_total_fn(lines)
    update: dict = {"lineas": lines, "observaciones": notes}
    if (p.subtotal, p.iva, p.total) != (totals.subtotal, totals.iva, totals.total):
        update.update(subtotal=totals.subtotal, iva=totals.iva, total=totals.total)
        changes.append("totales")
    if p.estado is not Estado.PENDIENTE_REVISION:
        update["estado"] = Estado.PENDIENTE_REVISION
        changes.append("estado")
    if changes:
        logger.info("Borrador corregido en codigo: %s.", ", ".join(changes))
    return p.model_copy(update=update)
