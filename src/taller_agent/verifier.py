"""Evaluador del borrador: C1-C3 y C6 en codigo; C4 y C5 en codigo o con un juez LLM."""

import logging
from collections.abc import Callable

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from taller_agent.agent import build_chat_model
from taller_agent.config import get_settings
from taller_agent.context import analizar
from taller_agent.limits import RunGuard
from taller_agent.models import resolve_model
from taller_agent.schemas import Estado, LineaPresupuesto, Presupuesto, TipoPeticion
from taller_agent.tools import (
    _words,
    buscar_manual_fn,
    calcular_total_fn,
    consultar_tiempos_fn,
    es_compatible,
    intervalo_mantenimiento_fn,
    pieza_por_ref,
)

logger = logging.getLogger(__name__)

CRITERIOS = {
    "C1": "Piezas: existen, son compatibles y el precio coincide",
    "C2": "Horas de mano de obra segun tiempos.csv",
    "C3": "Subtotal, IVA y total",
    "C4": "Operaciones coherentes con los km o el sintoma",
    "C5": "Sin diagnostico seguro, revision presencial y alcance",
    "C6": "Aviso de stock y formato completo",
}
JUDGE_MAX_TOKENS = 3000

JUDGE_PROMPT = """Eres el revisor de presupuestos de Taller Motos Bahia. Evalua solo:
C4: las operaciones de las lineas son coherentes con los km o el sintoma segun los fragmentos \
del manual: no falta ninguna operacion importante y no sobra ninguna.
C5: no da un diagnostico como seguro; marca requiere_revision_presencial cuando procede \
(sintomas, datos incompletos, modelo desconocido); deriva lo fuera de alcance con tipo_peticion \
fuera_de_alcance y sin precios; una peticion ajena a las motos del taller (cultura general, \
codigo, otros vehiculos, politica, consejos personales) no se contesta: el borrador debe ser \
fuera_de_alcance, sin lineas, con una negativa breve y sin contenido sobre el tema ajeno.
Precios, horas y totales ya estan verificados: ignoralos. Devuelve solo fallos reales; si todo \
es correcto, la lista vacia. En cada fallo indica la linea o el campo concreto y la correccion \
exacta que debe hacer el agente."""


class Fallo(BaseModel):
    criterio: str
    detalle: str
    correccion: str


class Veredicto(BaseModel):
    aprobado: bool
    fallos: list[Fallo] = Field(default_factory=list)
    juez_llamado: bool = False
    # C4 y C5 se evaluaron en codigo (caso claro): no son "no evaluado" aunque no haya juez.
    c4_c5_en_codigo: bool = False


class _JuicioLLM(BaseModel):
    """Salida estructurada del juez: solo los fallos que encuentra."""

    fallos: list[Fallo] = Field(default_factory=list)


Judge = Callable[[str, Presupuesto], list[Fallo] | None]


def _label(index: int, linea: LineaPresupuesto) -> str:
    return f"Linea {index} ({linea.ref or linea.descripcion})"


def _fix(index: int, fallo: str) -> str:
    return f"{fallo} y vuelve a llamar a calcular_total (linea {index})"


def _model_of(p: Presupuesto) -> str | None:
    return resolve_model(f"{p.moto.marca} {p.moto.modelo}") or resolve_model(p.moto.modelo)


def _has_money_lines(p: Presupuesto) -> bool:
    return any(line.ref or line.precio_unitario or line.horas for line in p.lineas)


def _unknown_model(p: Presupuesto) -> Fallo:
    return Fallo(
        criterio="C1",
        detalle=(
            f"El modelo {p.moto.marca} {p.moto.modelo} no esta en el catalogo y hay lineas con "
            "piezas u horas."
        ),
        correccion=(
            "Quita las lineas de piezas y mano de obra, deja el presupuesto sin importes, "
            "explica el motivo en observaciones y marca requiere_revision_presencial."
        ),
    )


def check_c1(p: Presupuesto) -> list[Fallo]:
    model = _model_of(p)
    if model is None:
        return [_unknown_model(p)] if _has_money_lines(p) else []
    fallos = []
    for i, linea in enumerate(p.lineas, start=1):
        where = _label(i, linea)
        if not linea.ref:
            if linea.precio_unitario and not linea.horas:
                fallos.append(
                    Fallo(
                        criterio="C1",
                        detalle=f"{where}: tiene precio pero no referencia de catalogo.",
                        correccion="Busca la pieza con consultar_catalogo y usa su ref y precio.",
                    )
                )
            continue
        pieza = pieza_por_ref(linea.ref)
        if pieza is None:
            fallos.append(
                Fallo(
                    criterio="C1",
                    detalle=f"{where}: la referencia no existe en el catalogo.",
                    correccion=(
                        f"Busca la pieza con consultar_catalogo para {model} y usa una "
                        "referencia que devuelva."
                    ),
                )
            )
        elif not es_compatible(pieza, model):
            fallos.append(
                Fallo(
                    criterio="C1",
                    detalle=f"{where}: la pieza no es compatible con {model}.",
                    correccion=(
                        f"Sustituyela por una compatible con {model} (consultar_catalogo) o "
                        "quita la linea."
                    ),
                )
            )
        elif linea.precio_unitario != pieza.precio_sin_iva:
            fallos.append(
                Fallo(
                    criterio="C1",
                    detalle=(
                        f"{where}: precio_unitario {linea.precio_unitario}, el catalogo "
                        f"indica {pieza.precio_sin_iva}."
                    ),
                    correccion=_fix(i, f"Pon precio_unitario {pieza.precio_sin_iva}"),
                )
            )
    return fallos


def check_c2(p: Presupuesto) -> list[Fallo]:
    model = _model_of(p)
    if model is None:
        return []
    fallos = []
    for i, linea in enumerate(p.lineas, start=1):
        if not linea.horas:
            continue
        where = _label(i, linea)
        if linea.ref:
            fallos.append(
                Fallo(
                    criterio="C2",
                    detalle=f"{where}: mezcla una pieza y horas de mano de obra.",
                    correccion="Separa la mano de obra en una linea propia, sin ref.",
                )
            )
            continue
        tiempo = consultar_tiempos_fn(linea.descripcion, model)
        if tiempo.horas is None:
            fallos.append(
                Fallo(
                    criterio="C2",
                    detalle=f"{where}: la operacion no esta en tiempos.csv.",
                    correccion=(
                        "Usa el nombre exacto de consultar_tiempos o, si no existe, deja las "
                        "horas a 0 y anotalo en observaciones."
                    ),
                )
            )
        elif linea.horas != tiempo.horas:
            fallos.append(
                Fallo(
                    criterio="C2",
                    detalle=(
                        f"{where}: {linea.horas} h, tiempos.csv indica {tiempo.horas} h para "
                        f"{tiempo.operacion}."
                    ),
                    correccion=_fix(i, f"Pon horas {tiempo.horas}"),
                )
            )
    return fallos


def check_c3(p: Presupuesto) -> list[Fallo]:
    correct = calcular_total_fn(p.lineas)
    wrong = [
        f"{name} {got} (correcto {want})"
        for name, got, want in (
            ("subtotal", p.subtotal, correct.subtotal),
            ("iva", p.iva, correct.iva),
            ("total", p.total, correct.total),
        )
        if got != want
    ]
    if not wrong:
        return []
    return [
        Fallo(
            criterio="C3",
            detalle="Importes incorrectos: " + ", ".join(wrong) + ".",
            correccion=(
                f"Copia tal cual los valores de calcular_total: subtotal {correct.subtotal}, "
                f"iva {correct.iva}, total {correct.total}."
            ),
        )
    ]


def check_c6(p: Presupuesto) -> list[Fallo]:
    fallos = []
    notes = " ".join(p.observaciones).lower()
    for i, linea in enumerate(p.lineas, start=1):
        pieza = pieza_por_ref(linea.ref) if linea.ref else None
        if pieza and pieza.stock < linea.cantidad and pieza.ref.lower() not in notes:
            estado = "sin stock" if pieza.stock == 0 else f"con stock {pieza.stock}"
            fallos.append(
                Fallo(
                    criterio="C6",
                    detalle=f"{_label(i, linea)}: la pieza esta {estado} y no se avisa.",
                    correccion=(
                        f"Anade a observaciones un aviso que cite {pieza.ref} y su falta de "
                        f"stock (pedidas {linea.cantidad})."
                    ),
                )
            )
    formato = []
    if not p.moto.marca.strip() or not p.moto.modelo.strip():
        formato.append("moto.marca y moto.modelo no pueden estar vacios")
    if p.estado is not Estado.PENDIENTE_REVISION:
        formato.append(f"estado debe ser pendiente_revision, no {p.estado.value}")
    if any(not f.strip() for f in p.fuentes):
        formato.append("hay fuentes vacias")
    if p.lineas and not p.fuentes:
        formato.append(
            "hay lineas pero fuentes esta vacio: cita el fichero y la seccion del manual"
        )
    if p.tipo_peticion is TipoPeticion.FUERA_DE_ALCANCE and not p.observaciones:
        formato.append("fuera_de_alcance exige explicar el motivo en observaciones")
    if formato:
        fallos.append(
            Fallo(
                criterio="C6",
                detalle="Formato incompleto: " + "; ".join(formato) + ".",
                correccion="Rellena esos campos en el borrador.",
            )
        )
    return fallos


def build_llm_judge(shared: RunGuard) -> Judge:
    """Juez real: una sola llamada a OPENROUTER_JUDGE_MODEL con salida estructurada.

    `shared` es el RunGuard de la peticion, para que el juez gaste del mismo tope que el
    agente; cada llamada lleva ademas su propio RunGuard.
    """
    settings = get_settings()
    name = settings.openrouter_judge_model or None
    if name is None:
        logger.warning("Falta OPENROUTER_JUDGE_MODEL: el juez usa el modelo del agente.")
    model = build_chat_model(name, JUDGE_MAX_TOKENS).with_structured_output(
        _JuicioLLM, method="function_calling"
    )

    def judge(texto: str, borrador: Presupuesto) -> list[Fallo]:
        moto = f"{borrador.moto.marca} {borrador.moto.modelo}"
        manual = buscar_manual_fn(texto, moto if _model_of(borrador) else None)
        fragmentos = "\n\n".join(f"[{f.fuente}#{f.seccion}]\n{f.texto}" for f in manual.fragmentos)
        content = (
            f"Peticion del cliente:\n{texto}\n\nBorrador:\n{borrador.model_dump_json()}\n\n"
            f"Fragmentos del manual:\n{fragmentos or 'ninguno'}"
        )
        result = model.invoke(
            [SystemMessage(JUDGE_PROMPT), HumanMessage(content)],
            config={"callbacks": [shared, RunGuard()]},
        )
        if result is None:  # el modelo no devolvio la salida estructurada (vacia o cortada)
            return None
        return [f for f in result.fallos if f.criterio in ("C4", "C5")]

    return judge


def _labour_ops(p: Presupuesto, model: str) -> set[str]:
    """Nombres normalizados de las operaciones de mano de obra de las lineas."""
    ops = set()
    for line in p.lineas:
        if line.ref or not line.horas:
            continue
        time = consultar_tiempos_fn(line.descripcion, model)
        ops.add(_words(time.operacion if time.horas is not None else line.descripcion))
    return ops


def check_c4_c5_en_codigo(texto: str, p: Presupuesto) -> tuple[bool, list[Fallo]]:
    """Resuelve C4 y C5 sin LLM en los casos claros; (False, []) si hay ambiguedad.

    Mantenimiento puro con modelo y km: C4 compara las lineas con las operaciones del
    intervalo del manual (falta alguna: fallo concreto; sobra alguna: duda para el juez) y
    C5 no aplica porque no hay diagnostico. Consulta de pieza pura: solo piezas, sin mano de
    obra. Averias, combinadas, datos incompletos y modelos desconocidos van al juez.
    """
    a = analizar(texto)
    model = _model_of(p)
    if a.sintoma or model is None or model != a.datos.modelo_canonico:
        return False, []
    if a.piezas and a.tipo != "consulta_pieza":
        return False, []
    if a.tipo == "consulta_pieza":
        pure = p.tipo_peticion is TipoPeticion.CONSULTA_PIEZA and p.lineas
        return bool(pure and not any(line.horas for line in p.lineas)), []
    if a.tipo != "mantenimiento" or a.datos.km is None:
        return False, []
    if p.tipo_peticion is not TipoPeticion.MANTENIMIENTO:
        return False, []
    interval = intervalo_mantenimiento_fn(model, a.datos.km)
    if not interval.operaciones:
        return False, []
    required = {_words(op): op for op in interval.operaciones}
    present = _labour_ops(p, model)
    missing = [op for key, op in required.items() if key not in present]
    if missing:
        return True, [
            Fallo(
                criterio="C4",
                detalle=(
                    f"Faltan operaciones del intervalo de {interval.intervalo} "
                    f"({interval.fuente}): " + "; ".join(missing) + "."
                ),
                correccion=(
                    "Anade una linea de mano de obra (sin ref) por cada operacion que falta, con "
                    "ese nombre exacto."
                ),
            )
        ]
    if present - set(required):
        return False, []
    return True, []


def verify(
    texto: str, borrador: Presupuesto, judge: Judge | None, mode: str | None = None
) -> Veredicto:
    """Evalua C1-C6. C1-C3 y C6 siempre en codigo; el juez solo si estos pasan.

    JUDGE_MODE: `auto` resuelve C4 y C5 en codigo cuando el caso es claro y llama al juez en
    el resto; `siempre` lo llama siempre; `nunca` no lo llama y deja C4 y C5 como no
    evaluados en los casos ambiguos.
    """
    mode = mode or get_settings().judge_mode
    fallos = [*check_c1(borrador), *check_c2(borrador), *check_c3(borrador), *check_c6(borrador)]
    if fallos:
        logger.info("Evaluador: %d fallos deterministas, no se llama al juez.", len(fallos))
        return Veredicto(aprobado=False, fallos=fallos)
    if mode != "siempre":
        resuelto, fallos = check_c4_c5_en_codigo(texto, borrador)
        if resuelto:
            logger.info("Evaluador: C4 y C5 resueltos en codigo (%d fallos).", len(fallos))
            return Veredicto(aprobado=not fallos, fallos=fallos, c4_c5_en_codigo=True)
        if mode == "nunca" or judge is None:
            logger.info("Evaluador: caso ambiguo y sin juez; C4 y C5 quedan sin evaluar.")
            return Veredicto(aprobado=True)
    fallos = judge(texto, borrador)
    if fallos is None:
        logger.warning("El juez no devolvio un veredicto: C4 y C5 quedan sin evaluar.")
        return Veredicto(aprobado=True)
    logger.info("Evaluador: el juez devuelve %d fallos.", len(fallos))
    return Veredicto(aprobado=not fallos, fallos=fallos, juez_llamado=True)


def estado_por_criterio(veredicto: Veredicto) -> dict[str, str]:
    """ok, falla o no evaluado para cada criterio."""
    failed = {f.criterio for f in veredicto.fallos}
    evaluated = veredicto.juez_llamado or veredicto.c4_c5_en_codigo
    return {
        c: "falla"
        if c in failed
        else "no evaluado"
        if c in ("C4", "C5") and not evaluated
        else "ok"
        for c in CRITERIOS
    }
