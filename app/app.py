"""Interfaz Gradio: chat con el agente, panel del presupuesto, revision humana y borradores.

La logica (triaje en triage.py, formato, decisiones, limite de uso) vive en funciones puras; los
componentes de Gradio solo las conectan.
"""

import html
import logging
import time
from collections import deque
from decimal import Decimal, InvalidOperation
from pathlib import Path

import gradio as gr

from taller_agent import drafts, tracing, triage
from taller_agent.agent import ConfigError
from taller_agent.config import DRAFTS_DIR, LABOR_RATE_EUR, VAT_RATE
from taller_agent.limits import BudgetExceeded
from taller_agent.pipeline import (
    AgentApiError,
    RespuestaIncompleta,
    VerifiedResult,
    run_verified,
)
from taller_agent.ratelimit import DailyLimitReached
from taller_agent.schemas import Estado, LineaPresupuesto, Presupuesto, TipoPeticion
from taller_agent.tools import separar_lineas, suma_importes
from taller_agent.verifier import CRITERIOS, estado_por_criterio

logger = logging.getLogger(__name__)

EJEMPLOS = [
    "Mi Yamaha MT-07 tiene 20000 km, que le toca de mantenimiento?",
    "La Honda CB500F chirria al frenar y la palanca va blanda.",
    "Teneis pastillas de freno para una Honda CB500F y cuanto valen?",
    "Kawasaki Z650 con 12000 km: revision y ademas hace ruido al frenar.",
    "Podeis pintarme el deposito de mi coche y cambiarle el aceite?",
]
MAX_PETICIONES_POR_MINUTO = 3
MAX_TURNOS_ESTADO = 8
NUEVA_CONVERSACION = {"texto": "", "turnos": []}
TABLA_PIEZAS = ["Ref", "Descripcion", "Cantidad", "Precio unitario", "Importe"]
TABLA_MANO_OBRA = ["Operacion", "Horas", "Tarifa por hora", "Importe"]
MENSAJE_ALCANCE = (
    "La peticion no corresponde al taller: solo se presupuestan mantenimiento, averias y "
    "piezas de motos."
)
ETIQUETA_ESTADO = {
    Estado.PENDIENTE_REVISION: "Pendiente de revision en taller",
    Estado.NO_VERIFICADO: "Pendiente de revision en taller (el evaluador no lo dio por valido)",
    Estado.APROBADO: "Aprobado por el taller",
    Estado.EDITADO: "Editado y aprobado por el taller",
    Estado.RECHAZADO: "Rechazado por el taller",
}
ETIQUETA_CORTA = {
    Estado.PENDIENTE_REVISION: "Pendiente",
    Estado.NO_VERIFICADO: "Pendiente (sin verificar)",
    Estado.APROBADO: "Aprobado",
    Estado.EDITADO: "Editado",
    Estado.RECHAZADO: "Rechazado",
}
COLOR_ESTADO = {
    Estado.PENDIENTE_REVISION: "#b45309",
    Estado.NO_VERIFICADO: "#b45309",
    Estado.APROBADO: "#15803d",
    Estado.EDITADO: "#1d4ed8",
    Estado.RECHAZADO: "#b91c1c",
}
ETIQUETA_TIPO = {
    TipoPeticion.MANTENIMIENTO: "Mantenimiento por kilometraje",
    TipoPeticion.AVERIA: "Averia por sintoma",
    TipoPeticion.CONSULTA_PIEZA: "Consulta de pieza",
    TipoPeticion.COMBINADA: "Mantenimiento y averia",
    TipoPeticion.FUERA_DE_ALCANCE: "Fuera de alcance",
}
FILTROS = {
    "Todos": None,
    "Pendientes": drafts.PENDIENTES,
    "Aprobados": (Estado.APROBADO,),
    "Editados": (Estado.EDITADO,),
    "Rechazados": (Estado.RECHAZADO,),
}


class RateLimiter:
    """Limite sencillo de peticiones por ventana de tiempo; cada una cuesta dinero."""

    def __init__(self, maximo: int = MAX_PETICIONES_POR_MINUTO, ventana: float = 60.0) -> None:
        self.maximo, self.ventana = maximo, ventana
        self._marcas: deque[float] = deque()

    def espera(self, ahora: float | None = None) -> float:
        """Segundos hasta poder enviar (0 si se puede); si se puede, registra la peticion."""
        ahora = time.monotonic() if ahora is None else ahora
        while self._marcas and ahora - self._marcas[0] >= self.ventana:
            self._marcas.popleft()
        if len(self._marcas) >= self.maximo:
            return self.ventana - (ahora - self._marcas[0])
        self._marcas.append(ahora)
        return 0.0


def error_message(exc: Exception) -> str:
    """Explicacion para el cliente: sin trazas ni detalles internos largos."""
    if isinstance(exc, ConfigError):
        return f"El asistente no esta configurado todavia. Avisa al taller. ({exc})"
    if isinstance(exc, DailyLimitReached):
        return (
            "Hoy se ha agotado el limite diario de consultas al modelo. Puedes volver a "
            "intentarlo manana o llamar al taller."
        )
    if isinstance(exc, AgentApiError):
        detalle = str(exc)[:200]
        return (
            "No he podido consultar al modelo ahora mismo (limite de uso o fallo del servicio). "
            f"Prueba de nuevo en un minuto. Detalle: {detalle}"
        )
    if isinstance(exc, RespuestaIncompleta):
        return (
            "El modelo no ha conseguido terminar el borrador esta vez (respuesta vacia o "
            "cortada). Vuelve a intentarlo; si se repite, simplifica la peticion."
        )
    if isinstance(exc, BudgetExceeded):
        return (
            "He parado la peticion porque ha superado el tope de consumo permitido. "
            f"Prueba con una peticion mas concreta. ({exc})"
        )
    return "Ha ocurrido un error inesperado al preparar el presupuesto. Vuelve a intentarlo."


# --- Presentacion del presupuesto -----------------------------------------------------------


def eur(valor: Decimal | int | str) -> str:
    return f"{valor} EUR"


def moto_texto(p: Presupuesto) -> str:
    moto = p.moto
    texto = drafts.nombre_moto(moto.marca, moto.modelo)
    if moto.anio:
        texto += f" ({moto.anio})"
    if moto.km is not None:
        texto += f", {moto.km} km"
    return texto


def pieces_table(p: Presupuesto) -> list[list]:
    piezas, _ = separar_lineas(p.lineas)
    return [
        [li.ref or "", li.descripcion, li.cantidad, str(li.precio_unitario), str(importe)]
        for li, importe in piezas
    ]


def labor_table(p: Presupuesto) -> list[list]:
    _, operaciones = separar_lineas(p.lineas)
    return [
        [li.descripcion, str(li.horas), str(LABOR_RATE_EUR), str(importe)]
        for li, importe in operaciones
    ]


def totals_text(p: Presupuesto) -> str:
    piezas, operaciones = separar_lineas(p.lineas)
    return (
        "| Concepto | Importe |\n|---|---:|\n"
        f"| Subtotal piezas | {eur(suma_importes(piezas))} |\n"
        f"| Subtotal mano de obra | {eur(suma_importes(operaciones))} |\n"
        f"| Subtotal | {eur(p.subtotal)} |\n"
        f"| IVA ({VAT_RATE * 100:.0f} %) | {eur(p.iva)} |\n"
        f"| **Total** | **{eur(p.total)}** |"
    )


def status_html(estado: Estado) -> str:
    return (
        f'<span style="background:{COLOR_ESTADO[estado]};color:#fff;padding:2px 10px;'
        f'border-radius:12px;font-size:0.85em">{html.escape(ETIQUETA_ESTADO[estado])}</span>'
    )


def header_html(p: Presupuesto, meta: dict) -> str:
    """Cabecera: moto, tipo, estado y avisos (revision presencial y observaciones)."""
    avisos = []
    if p.requiere_revision_presencial:
        avisos.append(
            "Requiere revision presencial: el diagnostico definitivo se hace en el taller."
        )
    avisos += p.observaciones
    caja = ""
    if avisos:
        items = "".join(f"<li>{html.escape(a)}</li>" for a in avisos)
        caja = (
            '<div style="border-left:4px solid #d97706;background:rgba(217,119,6,0.12);'
            'padding:6px 12px;margin-top:8px"><b>Avisos</b>'
            f'<ul style="margin:4px 0">{items}</ul></div>'
        )
    demo = (
        ' <span style="opacity:0.6">(borrador de demostracion)</span>' if meta.get("demo") else ""
    )
    tipo = html.escape(ETIQUETA_TIPO[p.tipo_peticion])
    return (
        '<div><div style="font-size:1.2em;font-weight:600">'
        f"{html.escape(moto_texto(p))}{demo}</div>"
        f'<div style="margin:4px 0">Peticion: {tipo} &nbsp; {status_html(p.estado)}</div>'
        f"{caja}</div>"
    )


def confirmation_html(mensaje: str, estado: Estado | None = None, error: bool = False) -> str:
    if not mensaje:
        return ""
    color = "#b91c1c" if error else COLOR_ESTADO[estado or Estado.PENDIENTE_REVISION]
    return (
        f'<div style="border-left:4px solid {color};background:rgba(128,128,128,0.12);'
        f'padding:6px 12px;color:{color};font-weight:600">{html.escape(mensaje)}</div>'
    )


def verdict_rows(meta: dict) -> list[list[str]]:
    """Una fila por criterio: ok o falla con el detalle del fallo."""
    fallos: dict[str, list[str]] = {}
    for f in meta.get("fallos", []):
        fallos.setdefault(f["criterio"], []).append(f"{f['detalle']} Correccion: {f['correccion']}")
    return [
        [c, CRITERIOS[c], estado, " ".join(fallos.get(c, []))]
        for c, estado in meta.get("criterios", {}).items()
    ]


def usage_text(meta: dict) -> str:
    texto = f"Intentos: {meta.get('intentos', '-')}"
    uso = meta.get("uso")
    if uso:
        texto += (
            f"\n\nUso: {uso['llamadas']} llamadas al modelo, {uso['tokens']} tokens, "
            f"{uso['segundos']:.1f} s"
        )
    return texto


def chat_summary(p: Presupuesto, meta: dict) -> str:
    """Resumen en lenguaje natural del borrador para el cliente."""
    piezas, operaciones = separar_lineas(p.lineas)
    partes = []
    if piezas:
        partes.append(f"{len(piezas)} pieza(s): " + ", ".join(li.descripcion for li, _ in piezas))
    if operaciones:
        horas = sum((li.horas for li, _ in operaciones), Decimal("0"))
        nombres = ", ".join(li.descripcion for li, _ in operaciones)
        partes.append(f"mano de obra ({horas} h a {LABOR_RATE_EUR} EUR/h): {nombres}")
    moto = drafts.nombre_moto(p.moto.marca, p.moto.modelo)
    texto = f"Ya tienes un borrador de presupuesto para tu {moto}.\n\n"
    texto += ("Incluye " + "; ".join(partes) + ".") if partes else "De momento no incluye lineas."
    texto += f"\n\nImporte total: {eur(p.total)} (IVA del {VAT_RATE * 100:.0f} % incluido)."
    stock = [o for o in p.observaciones if o.lower().startswith("aviso de stock")]
    if stock:
        texto += "\n\nOjo con el stock: " + " ".join(stock)
    texto += (
        "\n\nUn mecanico lo revisara antes de confirmarte nada: es un borrador no vinculante. "
        "Tienes el detalle en el panel del presupuesto."
    )
    if p.requiere_revision_presencial:
        texto += " El diagnostico definitivo se hace en el taller."
    if meta.get("aprobado_evaluador") is False:
        texto += " El evaluador automatico ha dejado dudas, asi que se mirara con mas cuidado."
    return texto


def build_meta(text: str, result: VerifiedResult) -> dict:
    final = result.intentos[-1].veredicto
    return {
        "peticion": text,
        "trace_id": result.trace_id,
        "intentos": len(result.intentos),
        "aprobado_evaluador": result.aprobado,
        "criterios": estado_por_criterio(final),
        "fallos": [f.model_dump() for f in final.fallos],
        "uso": {"llamadas": result.llamadas, "tokens": result.tokens, "segundos": result.segundos},
    }


# --- Edicion, envio y revision --------------------------------------------------------------


def _decimal(valor) -> Decimal:
    return Decimal(str(valor or 0).replace(",", "."))


def parse_lines(piezas: list[list], operaciones: list[list]) -> list[LineaPresupuesto]:
    """Convierte las tablas editadas en lineas; ignora las filas sin descripcion."""
    lineas = []
    for numero, row in enumerate(piezas, start=1):
        if not str(row[1]).strip():
            continue
        try:
            lineas.append(
                LineaPresupuesto(
                    descripcion=str(row[1]).strip(),
                    ref=str(row[0]).strip() or None,
                    cantidad=int(float(row[2] or 1)),
                    precio_unitario=_decimal(row[3]),
                )
            )
        except (ValueError, InvalidOperation) as exc:
            raise ValueError(f"Pieza {numero}: cantidad o precio no son validos.") from exc
    for numero, row in enumerate(operaciones, start=1):
        if not str(row[0]).strip():
            continue
        try:
            horas = _decimal(row[1])
        except InvalidOperation as exc:
            raise ValueError(f"Mano de obra {numero}: las horas no son validas.") from exc
        if horas <= 0:
            raise ValueError(f"Mano de obra {numero}: indica las horas (mayor que cero).")
        lineas.append(LineaPresupuesto(descripcion=str(row[0]).strip(), horas=horas))
    return lineas


def submit_request(text: str, limiter: RateLimiter, directorio: Path | None = None):
    """Ejecuta la peticion y guarda el borrador. Devuelve (ruta, presupuesto, meta) o un aviso."""
    if not text.strip():
        return None, "Escribe una peticion antes de enviarla."
    espera = limiter.espera()
    if espera > 0:
        return None, f"Demasiadas peticiones seguidas: espera {espera:.0f} s."
    try:
        result = run_verified(text)
    except (ConfigError, AgentApiError, BudgetExceeded, RespuestaIncompleta) as exc:
        logger.warning("Peticion fallida: %s", exc)
        return None, error_message(exc)
    except Exception as exc:
        logger.exception("Fallo inesperado en la peticion")
        return None, error_message(exc)
    presupuesto = result.presupuesto
    if presupuesto.tipo_peticion == TipoPeticion.FUERA_DE_ALCANCE and not presupuesto.lineas:
        notas = " ".join(presupuesto.observaciones)
        return None, f"{MENSAJE_ALCANCE} {notas}".strip()
    meta = build_meta(text, result)
    path = drafts.save_draft(presupuesto, meta, directorio)
    return (path, presupuesto, meta), ""


def review(
    path: Path | None,
    decision: Estado,
    comentario: str,
    piezas: list[list],
    operaciones: list[list],
    observaciones: str,
):
    """Aplica la decision humana al borrador y la envia a Langfuse. Devuelve (vista, aviso)."""
    if path is None:
        return None, "No hay ningun borrador seleccionado."
    lineas = obs = None
    if decision == Estado.EDITADO:
        try:
            lineas = parse_lines(piezas, operaciones)
        except ValueError as exc:
            return None, str(exc)
        obs = [o.strip() for o in observaciones.splitlines() if o.strip()]
    presupuesto = drafts.apply_decision(path, decision, comentario, lineas, obs)
    _, meta = drafts.load_draft(path)
    try:
        tracing.score_human_decision(meta.get("trace_id"), decision.value, comentario or None)
        tracing.flush()
    except Exception:
        logger.exception("No se pudo enviar la decision a Langfuse")
    return (presupuesto, meta), f"Decision registrada: {ETIQUETA_ESTADO[decision].lower()}."


def filter_drafts(rows: list[dict], filtro: str) -> list[dict]:
    estados = FILTROS.get(filtro)
    if estados is None:
        return rows
    return [r for r in rows if Estado(r["estado"]) in estados]


def drafts_table(directorio: Path | None = None, filtro: str = "Todos") -> list[list]:
    rows = filter_drafts(drafts.list_drafts(directorio), filtro)
    return [
        [
            ETIQUETA_CORTA[Estado(d["estado"])],
            d["moto"],
            ETIQUETA_TIPO[TipoPeticion(d["tipo"])],
            eur(d["total"]),
            d["fecha"][:16].replace("T", " "),
            "demo" if d["demo"] else "",
            d["nombre"],
        ]
        for d in rows
    ]


ETIQUETA_CLIENTE = {
    Estado.PENDIENTE_REVISION: "En revisión por el taller",
    Estado.NO_VERIFICADO: "En revisión por el taller",
    Estado.APROBADO: "Confirmado por el taller",
    Estado.EDITADO: "Confirmado por el taller (con ajustes)",
    Estado.RECHAZADO: "El taller te contactará",
}


def _tabla_html(cabeceras: list[str], filas: list[list[str]], numericas: set[int]) -> str:
    th = "".join(
        f'<th class="{"num" if n in numericas else ""}">{html.escape(c)}</th>'
        for n, c in enumerate(cabeceras)
    )
    cuerpo = "".join(
        "<tr>"
        + "".join(
            f'<td class="{"num" if n in numericas else ""}">{html.escape(str(v))}</td>'
            for n, v in enumerate(fila)
        )
        + "</tr>"
        for fila in filas
    )
    return f"<table><thead><tr>{th}</tr></thead><tbody>{cuerpo}</tbody></table>"


def tarjeta_cliente_html(p: Presupuesto) -> str:
    """Presupuesto en solo lectura para el cliente: sin evaluador ni botones de decision."""
    piezas, operaciones = separar_lineas(p.lineas)
    bloques = []
    if piezas:
        filas = [
            [li.descripcion, li.cantidad, eur(li.precio_unitario), eur(imp)] for li, imp in piezas
        ]
        bloques.append(
            "<h4>Piezas</h4>"
            + _tabla_html(["Pieza", "Cant.", "Precio", "Importe"], filas, {1, 2, 3})
        )
    if operaciones:
        filas = [[li.descripcion, f"{li.horas} h", eur(imp)] for li, imp in operaciones]
        bloques.append(
            f"<h4>Mano de obra ({LABOR_RATE_EUR} EUR/h)</h4>"
            + _tabla_html(["Trabajo", "Tiempo", "Importe"], filas, {1, 2})
        )
    if not bloques:
        bloques.append('<p class="suave">De momento no hay líneas en el presupuesto.</p>')
    avisos = list(p.observaciones)
    if p.requiere_revision_presencial:
        avisos.insert(0, "El diagnóstico definitivo se hace en el taller.")
    caja = ""
    if avisos:
        items = "".join(f"<li>{html.escape(a)}</li>" for a in avisos)
        caja = f'<div class="aviso"><b>Ten en cuenta</b><ul>{items}</ul></div>'
    estado = html.escape(ETIQUETA_CLIENTE[p.estado])
    return (
        '<div class="tarjeta">'
        f'<div class="tarjeta-cab"><div class="moto">{html.escape(moto_texto(p))}</div>'
        f'<span class="pastilla">{estado}</span></div>' + "".join(bloques) + '<div class="totales">'
        f"<div><span>Subtotal</span><span>{eur(p.subtotal)}</span></div>"
        f"<div><span>IVA ({VAT_RATE * 100:.0f} %)</span><span>{eur(p.iva)}</span></div>"
        f'<div class="total"><span>Total</span><span>{eur(p.total)}</span></div></div>'
        + caja
        + '<p class="suave">Borrador no vinculante: un mecánico lo revisará antes de '
        "confirmártelo.</p></div>"
    )


PASOS = (
    ("Cuéntanos", "Escribe el modelo de tu moto y qué necesitas: revisión, avería o una pieza."),
    ("Preparamos el borrador", "El asistente calcula piezas, mano de obra e IVA."),
    ("Lo revisa un mecánico", "Nada se confirma hasta que el taller lo aprueba."),
)


def tarjeta_vacia_html() -> str:
    pasos = "".join(
        f'<div class="paso"><span class="num">{n}</span><div><b>{html.escape(t)}</b>'
        f"<br>{html.escape(d)}</div></div>"
        for n, (t, d) in enumerate(PASOS, start=1)
    )
    return f'<div class="tarjeta vacia"><h3>Tu presupuesto aparecerá aquí</h3>{pasos}</div>'


def hero_html(rol: str, titulo: str, subtitulo: str, clase: str) -> str:
    return (
        f'<div class="hero {clase}"><span class="rol">{html.escape(rol)}</span>'
        f"<h1>{html.escape(titulo)}</h1><p>{html.escape(subtitulo)}</p></div>"
    )


def stats_html(filas: list[dict]) -> str:
    """Contadores de la cola del taller: lo que hay que revisar de un vistazo."""
    cuenta = {e: 0 for e in Estado}
    for f in filas:
        cuenta[Estado(f["estado"])] += 1
    pendientes = cuenta[Estado.PENDIENTE_REVISION] + cuenta[Estado.NO_VERIFICADO]
    celdas = (
        ("Por revisar", pendientes, "pendiente"),
        ("Aprobados", cuenta[Estado.APROBADO] + cuenta[Estado.EDITADO], "aprobado"),
        ("Rechazados", cuenta[Estado.RECHAZADO], "rechazado"),
    )
    return (
        '<div class="stats">'
        + "".join(
            f'<div class="stat {clase}"><b>{n}</b><span>{html.escape(nombre)}</span></div>'
            for nombre, n, clase in celdas
        )
        + "</div>"
    )


def empty_header_html() -> str:
    return (
        '<div class="suave">Elige un borrador de la cola para revisarlo. Aquí podrás '
        "comprobar las piezas, la mano de obra y el veredicto del evaluador.</div>"
    )


CSS = """
.gradio-container { max-width: 1280px !important; margin: 0 auto; }
.hero { border-radius: 16px; padding: 20px 26px; color: #fff; margin-bottom: 4px; }
.hero h1 { margin: 6px 0 2px; font-size: 1.7em; color: #fff; }
.hero p { margin: 0; opacity: .92; color: #fff; }
.hero .rol { display: inline-block; background: rgba(255,255,255,.22); border-radius: 999px;
  padding: 2px 12px; font-size: .75em; letter-spacing: .08em; text-transform: uppercase; }
.hero-cliente { background: linear-gradient(135deg, #ea580c, #f59e0b); }
.hero-taller { background: linear-gradient(135deg, #0f172a, #334155); }
#vistas > .tab-wrapper, #vistas > div > .tab-wrapper { margin-bottom: 8px; }
#vistas .tab-wrapper button { font-size: 1.15em !important; font-weight: 700 !important;
  padding: 12px 26px !important; }
#vista-taller { border-left: 4px solid #334155; padding-left: 14px; }
#vista-cliente { border-left: 4px solid #ea580c; padding-left: 14px; }
.tarjeta { border: 1px solid var(--border-color-primary); border-radius: 14px; padding: 16px 18px;
  background: var(--background-fill-primary); }
.tarjeta h3, .tarjeta h4 { margin: 8px 0 6px; }
.tarjeta-cab { display: flex; justify-content: space-between; align-items: center; gap: 10px;
  flex-wrap: wrap; }
.tarjeta .moto { font-size: 1.2em; font-weight: 700; }
.pastilla { background: rgba(234,88,12,.15); color: #c2410c; border-radius: 999px;
  padding: 3px 12px; font-size: .82em; font-weight: 600; }
.tarjeta table { width: 100%; border-collapse: collapse; margin-bottom: 6px; }
.tarjeta th { text-align: left; font-size: .8em; opacity: .7; font-weight: 600;
  border-bottom: 1px solid var(--border-color-primary); padding: 4px 6px; }
.tarjeta table, .tarjeta th, .tarjeta td { border-left: 0; border-right: 0; border-top: 0; }
.tarjeta td { padding: 6px; border-bottom: 1px solid var(--border-color-primary); }
.tarjeta .num { text-align: right; white-space: nowrap; }
.totales { margin: 12px 0 6px auto; max-width: 280px; }
.totales div { display: flex; justify-content: space-between; padding: 2px 0; }
.totales .total { font-size: 1.25em; font-weight: 800; border-top: 2px solid #ea580c;
  margin-top: 4px; padding-top: 6px; }
.aviso { border-left: 4px solid #d97706; background: rgba(217,119,6,.12); padding: 6px 12px;
  border-radius: 6px; margin: 10px 0; }
.aviso ul { margin: 4px 0 0; padding-left: 18px; }
.suave { opacity: .7; font-size: .92em; }
.paso { display: flex; gap: 12px; align-items: flex-start; padding: 10px 0; }
.paso .num { background: #ea580c; color: #fff; width: 28px; height: 28px; flex: none;
  border-radius: 50%; display: flex; align-items: center; justify-content: center;
  font-weight: 700; }
.stats { display: flex; gap: 10px; }
.stat { flex: 1; border-radius: 12px; padding: 10px 14px; border: 1px solid
  var(--border-color-primary); display: flex; flex-direction: column; }
.stat b { font-size: 1.6em; }
.stat span { font-size: .82em; opacity: .75; }
.stat.pendiente b { color: #d97706; } .stat.aprobado b { color: #16a34a; }
.stat.rechazado b { color: #dc2626; }
#envio button, #enviar { min-height: 44px; }
"""

# La grabacion de pantalla (Screen Studio), la PWA y el historial de ejecuciones siguen activos
# en Gradio, pero no se muestran en el panel de configuracion.
OCULTAR_AJUSTES = """
.banner-wrap:has(.record-button),
.banner-wrap:has(> p > code),
.banner-wrap.history-section { display: none !important; }
"""

TEMA = gr.themes.Soft(primary_hue="orange", neutral_hue="slate")


def build_app(
    limiter: RateLimiter | None = None,
    directorio: Path | None = None,
    triage_llm: triage.TriajeLLM | None = None,
) -> gr.Blocks:
    limiter = limiter or RateLimiter()
    folder = directorio or DRAFTS_DIR

    def view(presupuesto: Presupuesto, meta: dict) -> list:
        fuentes = "\n".join(f"- {f}" for f in presupuesto.fuentes) or "Sin fuentes."
        return [
            header_html(presupuesto, meta),
            pieces_table(presupuesto),
            labor_table(presupuesto),
            totals_text(presupuesto),
            "\n".join(presupuesto.observaciones),
            "\n".join(["**Fuentes del manual**", "", fuentes]),
            verdict_rows(meta),
            usage_text(meta),
        ]

    def buttons(activos: bool) -> list:
        return [gr.update(interactive=activos)] * 3

    with gr.Blocks(title="Taller Motos Bahia - Presupuestos") as demo:
        conv = gr.State(NUEVA_CONVERSACION)
        ultimo = gr.State(None)
        path_state = gr.State(None)
        with gr.Tabs(elem_id="vistas"):
            # ---------------- Vista de cliente ----------------
            with gr.Tab("Cliente: pide tu presupuesto", elem_id="vista-cliente"):
                gr.HTML(
                    hero_html(
                        "Vista de cliente",
                        "Taller Motos Bahía",
                        "Cuéntanos qué necesita tu moto y te preparamos un borrador de "
                        "presupuesto. Siempre lo revisa un mecánico antes de confirmarse.",
                        "hero-cliente",
                    )
                )
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5):
                        chatbot = gr.Chatbot(
                            height=460,
                            show_label=False,
                            placeholder="Escribe el modelo de tu moto y qué necesitas.",
                        )
                        with gr.Row():
                            texto = gr.Textbox(
                                show_label=False,
                                placeholder="Por ejemplo: mi MT-07 tiene 20000 km, ¿qué le toca?",
                                lines=1,
                                max_lines=4,
                                scale=6,
                            )
                            enviar = gr.Button(
                                "Enviar", variant="primary", scale=1, elem_id="enviar"
                            )
                        gr.Examples(
                            examples=[[e] for e in EJEMPLOS],
                            inputs=texto,
                            label="Prueba con un ejemplo",
                        )
                        nueva = gr.Button("Empezar una conversación nueva", size="sm")
                    with gr.Column(scale=4):
                        tarjeta = gr.HTML(tarjeta_vacia_html())
            # ---------------- Vista de taller ----------------
            with gr.Tab("Taller: revisión de borradores", elem_id="vista-taller") as tab_taller:
                gr.HTML(
                    hero_html(
                        "Vista de taller · uso interno",
                        "Revisión de borradores",
                        "Aprueba, edita o rechaza cada presupuesto antes de que llegue al cliente.",
                        "hero-taller",
                    )
                )
                estadisticas = gr.HTML()
                with gr.Row(equal_height=False):
                    with gr.Column(scale=4):
                        filtro = gr.Radio(
                            choices=list(FILTROS), value="Pendientes", label="Mostrar"
                        )
                        tabla_borradores = gr.Dataframe(
                            headers=[
                                "Estado",
                                "Moto",
                                "Tipo",
                                "Total",
                                "Fecha",
                                "Origen",
                                "Borrador",
                            ],
                            interactive=False,
                            label="Cola de borradores (pulsa una fila para revisarla)",
                        )
                        refrescar = gr.Button("Actualizar lista", size="sm")
                    with gr.Column(scale=6):
                        cabecera = gr.HTML(empty_header_html())
                        gr.Markdown("**Piezas**")
                        piezas = gr.Dataframe(
                            headers=TABLA_PIEZAS,
                            datatype=["str", "str", "number", "str", "str"],
                            type="array",
                            interactive=True,
                            static_columns=[4],
                            show_label=False,
                        )
                        gr.Markdown("**Mano de obra**")
                        mano_obra = gr.Dataframe(
                            headers=TABLA_MANO_OBRA,
                            datatype=["str", "str", "str", "str"],
                            type="array",
                            interactive=True,
                            static_columns=[2, 3],
                            show_label=False,
                        )
                        totales = gr.Markdown()
                        with gr.Group():
                            gr.Markdown("**Decisión del taller**")
                            comentario = gr.Textbox(label="Comentario (opcional)", lines=2)
                            with gr.Row():
                                aprobar = gr.Button("Aprobar", variant="primary", interactive=False)
                                editar = gr.Button("Guardar cambios", interactive=False)
                                rechazar = gr.Button("Rechazar", variant="stop", interactive=False)
                            confirmacion = gr.HTML()
                        with gr.Accordion("Editar observaciones", open=False):
                            observaciones = gr.Textbox(
                                label=(
                                    "Observaciones y avisos (una por línea; "
                                    "se guardan con Guardar cambios)"
                                ),
                                lines=4,
                            )
                        fuentes = gr.Markdown()
                        with gr.Accordion("Veredicto del evaluador (C1-C6)", open=False):
                            veredicto = gr.Dataframe(
                                headers=["Criterio", "Descripcion", "Resultado", "Detalle"],
                                interactive=False,
                                show_label=False,
                            )
                        with gr.Accordion("Intentos y uso", open=False):
                            uso = gr.Markdown()

        vista = [cabecera, piezas, mano_obra, totales, observaciones, fuentes, veredicto, uso]
        botones = [aprobar, editar, rechazar]
        panel = [path_state, *vista, *botones, confirmacion]
        salidas = [chatbot, texto, enviar, conv, ultimo, tarjeta]
        sin_cambios = [gr.skip()] * 2

        def on_message(mensaje, historial, estado):
            historial = list(historial or [])
            mensaje = (mensaje or "").strip()
            if not mensaje:
                yield list(historial), "", gr.skip(), estado, *sin_cambios
                return
            historial.append({"role": "user", "content": mensaje})
            previo, turnos = estado.get("texto", ""), estado.get("turnos", [])
            decision = triage.sin_modelo(previo, mensaje)
            if decision is None:
                # La llamada al modelo tarda: se muestra que el asistente esta leyendo.
                historial.append({"role": "assistant", "content": "Leyendo tu mensaje..."})
                yield list(historial), "", gr.update(interactive=False), estado, *sin_cambios
                decision = triage.con_modelo(previo, turnos, mensaje, triage_llm)
                historial[-1] = {"role": "assistant", "content": decision.mensaje}
            else:
                historial.append({"role": "assistant", "content": decision.mensaje})
            if decision.tipo != "ajena":
                turnos = [*turnos, *historial[-2:]][-MAX_TURNOS_ESTADO:]
            estado = {"texto": decision.texto, "turnos": turnos}
            if decision.tipo != "listo":
                yield list(historial), "", gr.update(interactive=True), estado, *sin_cambios
                return
            yield list(historial), "", gr.update(interactive=False), estado, *sin_cambios
            historial.append(
                {
                    "role": "assistant",
                    "content": "Preparando el presupuesto, puede tardar un minuto...",
                }
            )
            yield list(historial), "", gr.update(interactive=False), estado, *sin_cambios
            outcome, aviso = submit_request(decision.texto, limiter, folder)
            if outcome is None:
                historial[-1] = {"role": "assistant", "content": aviso}
                yield list(historial), "", gr.update(interactive=True), estado, *sin_cambios
                return
            path, presupuesto, meta = outcome
            historial[-1] = {"role": "assistant", "content": chat_summary(presupuesto, meta)}
            yield (
                list(historial),
                "",
                gr.update(interactive=True),
                NUEVA_CONVERSACION,
                str(path),
                tarjeta_cliente_html(presupuesto),
            )

        gr.on(
            [enviar.click, texto.submit],
            on_message,
            [texto, chatbot, conv],
            salidas,
            concurrency_limit=1,
        )

        def on_new():
            return [], "", NUEVA_CONVERSACION, None, tarjeta_vacia_html()

        nueva.click(on_new, None, [chatbot, texto, conv, ultimo, tarjeta])

        def on_review(decision):
            def handler(path, comment, rows_piezas, rows_obra, obs):
                outcome, mensaje = review(
                    Path(path) if path else None, decision, comment, rows_piezas, rows_obra, obs
                )
                if outcome is None:
                    return [*[gr.skip()] * len(vista), confirmation_html(mensaje, error=True)]
                presupuesto, meta = outcome
                return [*view(presupuesto, meta), confirmation_html(mensaje, presupuesto.estado)]

            return handler

        on_refresh_cola = _refrescar(folder)
        for boton, decision in (
            (aprobar, Estado.APROBADO),
            (editar, Estado.EDITADO),
            (rechazar, Estado.RECHAZADO),
        ):
            boton.click(
                on_review(decision),
                [path_state, comentario, piezas, mano_obra, observaciones],
                [*vista, confirmacion],
            ).then(on_refresh_cola, filtro, [tabla_borradores, estadisticas])

        for disparador in (refrescar.click, filtro.change, tab_taller.select):
            disparador(on_refresh_cola, filtro, [tabla_borradores, estadisticas])
        demo.load(on_refresh_cola, filtro, [tabla_borradores, estadisticas])

        def on_open(evento: gr.SelectData):
            nombre = str(evento.row_value[-1]) if evento.row_value else ""
            if not nombre or Path(nombre).name != nombre or not (folder / nombre).exists():
                return [gr.skip()] * len(panel)
            path = folder / nombre
            presupuesto, meta = drafts.load_draft(path)
            return [str(path), *view(presupuesto, meta), *buttons(True), ""]

        tabla_borradores.select(on_open, None, panel)
    return demo


def _refrescar(folder: Path):
    def on_refresh(filtro_actual):
        todos = drafts.list_drafts(folder)
        return drafts_table(folder, filtro_actual), stats_html(todos)

    return on_refresh


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    build_app().launch(theme=TEMA, footer_links=["settings"], css=CSS + OCULTAR_AJUSTES)


if __name__ == "__main__":
    main()
