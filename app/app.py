"""Interfaz Gradio: nueva peticion, revision humana y lista de borradores.

La logica (formato, decisiones, limite de uso) vive en funciones puras; los componentes de
Gradio solo las conectan.
"""

import logging
import time
from collections import deque
from decimal import Decimal, InvalidOperation
from pathlib import Path

import gradio as gr

from taller_agent import drafts, tracing
from taller_agent.agent import ConfigError
from taller_agent.config import DRAFTS_DIR
from taller_agent.limits import BudgetExceeded
from taller_agent.pipeline import AgentApiError, VerifiedResult, run_verified
from taller_agent.schemas import Estado, LineaPresupuesto, Presupuesto, TipoPeticion
from taller_agent.tools import importe_linea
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
TABLA_LINEAS = ["Descripcion", "Ref", "Cantidad", "Precio unitario", "Horas", "Importe"]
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
    if isinstance(exc, ConfigError):
        return f"Falta configuracion: {exc}"
    if isinstance(exc, AgentApiError):
        return f"Error al llamar al modelo: {exc}"
    if isinstance(exc, BudgetExceeded):
        return f"Se detuvo la peticion por el tope de consumo: {exc}"
    return "Error inesperado al procesar la peticion. Revisa el registro y vuelve a intentarlo."


def lines_table(p: Presupuesto) -> list[list]:
    return [
        [
            li.descripcion,
            li.ref or "",
            li.cantidad,
            str(li.precio_unitario),
            str(li.horas),
            str(importe_linea(li)),
        ]
        for li in p.lineas
    ]


def totals_text(p: Presupuesto) -> str:
    return f"Subtotal: {p.subtotal} EUR | IVA: {p.iva} EUR | **Total: {p.total} EUR**"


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
    uso = meta.get("uso")
    if not uso:
        return ""
    return (
        f"Uso: {uso['llamadas']} llamadas al modelo, {uso['tokens']} tokens, "
        f"{uso['segundos']:.1f} s"
    )


def status_text(p: Presupuesto) -> str:
    text = f"**Estado: {ETIQUETA_ESTADO[p.estado]}**"
    if p.requiere_revision_presencial:
        text += " (requiere revision presencial)"
    return text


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


def parse_lines(rows: list[list]) -> list[LineaPresupuesto]:
    """Convierte la tabla editada en lineas; ignora las filas vacias."""
    lineas = []
    for number, row in enumerate(rows, start=1):
        if not str(row[0]).strip():
            continue
        try:
            lineas.append(
                LineaPresupuesto(
                    descripcion=str(row[0]).strip(),
                    ref=str(row[1]).strip() or None,
                    cantidad=int(float(row[2] or 1)),
                    precio_unitario=Decimal(str(row[3] or 0).replace(",", ".")),
                    horas=Decimal(str(row[4] or 0).replace(",", ".")),
                )
            )
        except (ValueError, InvalidOperation) as exc:
            raise ValueError(f"Fila {number}: cantidad, precio u horas no son validos.") from exc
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
    except (ConfigError, AgentApiError, BudgetExceeded) as exc:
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
    rows: list[list],
    observaciones: str,
):
    """Aplica la decision humana al borrador y la envia a Langfuse. Devuelve (vista, aviso)."""
    if path is None:
        return None, "No hay ningun borrador seleccionado."
    lineas = obs = None
    if decision == Estado.EDITADO:
        try:
            lineas = parse_lines(rows)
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
    return (presupuesto, meta), f"Decision registrada: {decision.value}."


def drafts_table(directorio: Path | None = None) -> list[list]:
    return [
        [d["nombre"], d["estado"], d["moto"], d["tipo"], str(d["total"]), d["fecha"]]
        for d in drafts.list_drafts(directorio)
    ]


def build_app(limiter: RateLimiter | None = None, directorio: Path | None = None) -> gr.Blocks:
    limiter = limiter or RateLimiter()
    folder = directorio or DRAFTS_DIR

    def view(presupuesto: Presupuesto, meta: dict):
        fuentes = "\n".join(f"- {f}" for f in presupuesto.fuentes) or "Sin fuentes."
        return (
            status_text(presupuesto),
            lines_table(presupuesto),
            totals_text(presupuesto),
            verdict_rows(meta),
            f"Intentos: {meta.get('intentos', '-')}",
            fuentes,
            "\n".join(presupuesto.observaciones),
            usage_text(meta),
        )

    with gr.Blocks(title="Taller Motos Bahia - Presupuestos") as demo:
        gr.Markdown("# Taller Motos Bahia: borradores de presupuesto")
        path_state = gr.State(None)
        aviso = gr.Markdown()
        with gr.Tabs() as tabs:
            with gr.Tab("Nueva peticion", id="nueva"):
                texto = gr.Textbox(label="Peticion del cliente", lines=3)
                gr.Examples(examples=[[e] for e in EJEMPLOS], inputs=texto, label="Ejemplos")
                enviar = gr.Button("Enviar peticion", variant="primary")
            with gr.Tab("Borradores", id="borradores"):
                tabla_borradores = gr.Dataframe(
                    headers=["Borrador", "Estado", "Moto", "Tipo", "Total", "Fecha"],
                    value=lambda: drafts_table(folder),
                    interactive=False,
                    label="Pendientes y revisados",
                )
                with gr.Row():
                    selector = gr.Dropdown(label="Borrador", choices=[], scale=3)
                    refrescar = gr.Button("Actualizar lista")
                    abrir = gr.Button("Abrir borrador")
        gr.Markdown("## Borrador")
        estado_md = gr.Markdown()
        lineas = gr.Dataframe(
            headers=TABLA_LINEAS,
            datatype=["str", "str", "number", "str", "str", "str"],
            type="array",
            interactive=True,
            static_columns=[5],
            label="Lineas (editables para la opcion Editar)",
        )
        totales = gr.Markdown()
        veredicto = gr.Dataframe(
            headers=["Criterio", "Descripcion", "Resultado", "Detalle"],
            interactive=False,
            label="Veredicto del evaluador",
        )
        intentos = gr.Markdown()
        fuentes = gr.Markdown()
        observaciones = gr.Textbox(label="Observaciones (una por linea)", lines=4)
        uso = gr.Markdown()
        gr.Markdown("## Revision en taller")
        comentario = gr.Textbox(label="Comentario", lines=2)
        with gr.Row():
            aprobar = gr.Button("Aprobar", variant="primary")
            editar = gr.Button("Editar")
            rechazar = gr.Button("Rechazar", variant="stop")

        vista = [estado_md, lineas, totales, veredicto, intentos, fuentes, observaciones, uso]

        def on_submit(text):
            idle = [gr.skip()] * (len(vista) + 1)
            yield [
                gr.update(interactive=False),
                "Procesando la peticion, puede tardar un minuto.",
            ] + idle
            outcome, message = submit_request(text, limiter, folder)
            if outcome is None:
                yield [gr.update(interactive=True), message] + idle
                return
            path, presupuesto, meta = outcome
            yield [
                gr.update(interactive=True),
                "Borrador generado.",
                str(path),
                *view(presupuesto, meta),
            ]

        enviar.click(
            on_submit,
            texto,
            [enviar, aviso, path_state, *vista],
            concurrency_limit=1,
        )

        def on_review(decision):
            def handler(path, comment, rows, obs):
                outcome, message = review(
                    Path(path) if path else None, decision, comment, rows, obs
                )
                if outcome is None:
                    return [message] + [gr.skip()] * len(vista)
                return [message, *view(*outcome)]

            return handler

        for boton, decision in (
            (aprobar, Estado.APROBADO),
            (editar, Estado.EDITADO),
            (rechazar, Estado.RECHAZADO),
        ):
            boton.click(
                on_review(decision),
                [path_state, comentario, lineas, observaciones],
                [aviso, *vista],
            )

        def on_refresh():
            choices = [
                (f"{d['nombre']} ({d['estado']})", d["nombre"]) for d in drafts.list_drafts(folder)
            ]
            return drafts_table(folder), gr.update(choices=choices)

        def on_open(name):
            if not name or Path(name).name != name:
                return [gr.skip()] * (len(vista) + 3)
            path = folder / name
            presupuesto, meta = drafts.load_draft(path)
            return [str(path), gr.Tabs(selected="nueva"), "", *view(presupuesto, meta)]

        refrescar.click(on_refresh, None, [tabla_borradores, selector])
        demo.load(on_refresh, None, [tabla_borradores, selector])
        abrir.click(on_open, selector, [path_state, tabs, aviso, *vista])
    return demo


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    build_app().launch(theme=gr.themes.Default())


if __name__ == "__main__":
    main()
