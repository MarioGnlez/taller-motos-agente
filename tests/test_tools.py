import json
from decimal import Decimal
from pathlib import Path

import pytest

from taller_agent.models import resolve_model
from taller_agent.schemas import Estado, LineaPresupuesto, Moto, Presupuesto, TipoPeticion
from taller_agent.tools import (
    TOOLS,
    calcular_total,
    calcular_total_fn,
    consultar_catalogo_fn,
    consultar_tiempos_fn,
    guardar_borrador_fn,
)


@pytest.mark.parametrize(
    "text",
    ["mt07", "MT-07", "yamaha mt 07", "Yamaha MT-07", "revision 20000 km MT-07"],
)
def test_resolve_model_tolerates_spelling(text: str):
    assert resolve_model(text) == "Yamaha MT-07"


def test_resolve_model_unknown_or_ambiguous():
    assert resolve_model("Ducati Monster") is None
    assert resolve_model("yamaha") is None
    assert resolve_model("") is None


def test_catalog_includes_out_of_stock_parts():
    result = consultar_catalogo_fn("R 1250 GS", categoria="filtros")
    assert result.modelo == "BMW R 1250 GS"
    sin_stock = [p for p in result.piezas if p.stock == 0]
    assert {p.ref for p in sin_stock} >= {"FIL-ACE-004"}


def test_catalog_unknown_model_returns_empty_with_message():
    result = consultar_catalogo_fn("Ducati Monster")
    assert result.piezas == []
    assert result.modelo is None
    assert "Ducati Monster" in result.mensaje


def test_catalog_ktm_has_few_parts():
    result = consultar_catalogo_fn("ktm 390 duke")
    assert 0 < len(result.piezas) < len(consultar_catalogo_fn("mt07").piezas) / 2


def test_catalog_filters_by_category_and_text():
    result = consultar_catalogo_fn("mt07", categoria="Frenos", texto="pastillas delanteras")
    assert result.piezas
    assert all(p.categoria == "frenos" for p in result.piezas)
    assert all("pastillas delanteras" in p.descripcion.lower() for p in result.piezas)
    assert consultar_catalogo_fn("mt07", texto="inexistente").mensaje


def test_times_specific_row_beats_generic():
    result = consultar_tiempos_fn("cambio de kit de cadena", "MT-07")
    assert (result.horas, result.especifico) == (Decimal("1.25"), True)


def test_times_falls_back_to_generic():
    result = consultar_tiempos_fn("cambio de kit de cadena", "Honda CB500F")
    assert (result.horas, result.especifico) == (Decimal("1.5"), False)


def test_times_unknown_operation_and_model():
    assert consultar_tiempos_fn("pintura del deposito", "MT-07").horas is None
    result = consultar_tiempos_fn("cambio de aceite y filtro", "Ducati Monster")
    assert result.horas is None and result.mensaje


def test_calcular_total_exact_figures():
    lineas = [
        LineaPresupuesto(
            descripcion="Aceite", ref="ACE-MOT-001", cantidad=4, precio_unitario=Decimal("9.80")
        ),
        LineaPresupuesto(descripcion="Cambio de aceite", horas=Decimal("0.5")),
        LineaPresupuesto(
            descripcion="Kit", horas=Decimal("1.25"), precio_unitario=Decimal("0.333")
        ),
    ]
    totales = calcular_total_fn(lineas)
    # 39.20 + 24.00 + (0.333 + 60.00 = 60.333 -> 60.33)
    assert totales.subtotal == Decimal("123.53")
    assert totales.iva == Decimal("25.94")
    assert totales.total == Decimal("149.47")


def test_calcular_total_empty():
    assert calcular_total_fn([]).total == Decimal("0")


def test_langchain_tool_wrapper():
    result = calcular_total.invoke({"lineas": [{"descripcion": "Revision", "horas": "1"}]})
    assert result == {"subtotal": "48.00", "iva": "10.08", "total": "58.08"}
    assert len(TOOLS) == 5


def test_guardar_borrador_writes_json_and_markdown(tmp_path: Path):
    budget = Presupuesto(
        moto=Moto(marca="Yamaha", modelo="MT-07", anio=2021, km=19800),
        tipo_peticion=TipoPeticion.MANTENIMIENTO,
        lineas=[LineaPresupuesto(descripcion="Cambio de aceite", horas=Decimal("0.5"))],
        subtotal=Decimal("24.00"),
        iva=Decimal("5.04"),
        total=Decimal("29.04"),
        estado=Estado.APROBADO,
    )
    first = guardar_borrador_fn(budget, tmp_path)
    second = guardar_borrador_fn(budget, tmp_path)
    assert first.ruta_json != second.ruta_json
    data = json.loads(first.ruta_json.read_text(encoding="utf-8"))
    assert data["estado"] == "pendiente_revision"
    assert data["moto"]["km"] == 19800
    markdown = first.ruta_markdown.read_text(encoding="utf-8")
    assert "Total: 29.04 EUR" in markdown
    assert len(list(tmp_path.iterdir())) == 4
