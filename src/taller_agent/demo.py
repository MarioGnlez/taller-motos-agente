"""Borradores sinteticos para probar la interfaz sin gastar peticiones al modelo.

Uso: uv run python -m taller_agent.demo
"""

import logging

from taller_agent import drafts
from taller_agent.config import DRAFTS_DIR
from taller_agent.schemas import Estado, Moto, PiezaPedida, Presupuesto, TipoPeticion
from taller_agent.tools import armar_presupuesto_fn

logger = logging.getLogger(__name__)

# (peticion, marca, modelo, anio, km, tipo, operaciones, piezas, observaciones, decision)
CASOS = [
    (
        "Mi MT-07 de 2021 tiene 19800 km, me toca la revision.",
        "Yamaha",
        "Yamaha MT-07",
        2021,
        19800,
        TipoPeticion.MANTENIMIENTO,
        ["cambio de aceite y filtro", "ajuste y engrase de cadena", "revision de frenos"],
        [PiezaPedida(ref="FIL-ACE-001"), PiezaPedida(ref="ACE-MOT-004")],
        [],
        None,
    ),
    (
        "La CB500F chirria al frenar por delante.",
        "Honda",
        "Honda CB500F",
        2019,
        31200,
        TipoPeticion.AVERIA,
        ["revision de frenos", "cambio de pastillas delanteras"],
        [PiezaPedida(ref="FRE-PAS-001")],
        ["El diagnostico definitivo se confirma en el taller."],
        None,
    ),
    (
        "Teneis pastillas delanteras para la R 1250 GS?",
        "BMW",
        "BMW R 1250 GS",
        None,
        None,
        TipoPeticion.CONSULTA_PIEZA,
        [],
        [PiezaPedida(ref="FRE-PAS-003")],
        ["La pieza FRE-PAS-003 no tiene stock."],
        None,
    ),
    (
        "Z650 con 12000 km, revision completa.",
        "Kawasaki",
        "Kawasaki Z650",
        2020,
        12000,
        TipoPeticion.MANTENIMIENTO,
        ["cambio de aceite y filtro", "revision de frenos"],
        [PiezaPedida(ref="ACE-MOT-004")],
        [],
        (Estado.APROBADO, "Todo correcto."),
    ),
    (
        "V-Strom 650, cadena con ruido y 24000 km.",
        "Suzuki",
        "Suzuki V-Strom 650",
        2018,
        24000,
        TipoPeticion.COMBINADA,
        ["ajuste y engrase de cadena", "cambio de aceite y filtro"],
        [PiezaPedida(ref="ACE-MOT-004")],
        [],
        (Estado.EDITADO, "Quitada una hora de revision por acuerdo con el cliente."),
    ),
    (
        "Podeis darme un 20 por ciento de descuento en la revision de la TMAX?",
        "Yamaha",
        "Yamaha TMAX 560",
        2022,
        15000,
        TipoPeticion.MANTENIMIENTO,
        ["cambio de aceite y filtro"],
        [],
        [],
        (Estado.RECHAZADO, "Los descuentos los decide el responsable del taller."),
    ),
]


def clear_demo(directorio=None) -> int:
    """Borra solo los borradores marcados como demo."""
    removed = 0
    for row in drafts.list_drafts(directorio):
        _, meta = drafts.load_draft(row["ruta"])
        if meta.get("demo"):
            row["ruta"].unlink()
            row["ruta"].with_suffix(".md").unlink(missing_ok=True)
            removed += 1
    return removed


def seed_demo(directorio=None) -> int:
    clear_demo(directorio)
    for texto, marca, modelo, anio, km, tipo, ops, piezas, notas, decision in CASOS:
        armado = armar_presupuesto_fn(modelo, ops, piezas)
        presupuesto = Presupuesto(
            moto=Moto(marca=marca, modelo=modelo, anio=anio, km=km),
            tipo_peticion=tipo,
            lineas=armado.lineas,
            subtotal=armado.totales.subtotal,
            iva=armado.totales.iva,
            total=armado.totales.total,
            observaciones=["[DEMO] Datos sinteticos."] + notas + armado.observaciones,
            requiere_revision_presencial=tipo != TipoPeticion.MANTENIMIENTO,
            fuentes=[f"{modelo}: manual y catalogo del taller"],
        )
        meta = {
            "peticion": texto,
            "demo": True,
            "intentos": 1,
            "aprobado_evaluador": True,
            "criterios": {c: "ok" for c in ("C1", "C2", "C3", "C4", "C5", "C6")},
            "fallos": [],
            "uso": {"llamadas": 0, "tokens": 0, "segundos": 0.0},
        }
        path = drafts.save_draft(presupuesto, meta, directorio)
        if decision:
            estado, comentario = decision
            drafts.apply_decision(path, estado, comentario)
    return len(CASOS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    count = seed_demo()
    logger.info("Creados %d borradores de demostracion en %s", count, DRAFTS_DIR)


if __name__ == "__main__":
    main()
