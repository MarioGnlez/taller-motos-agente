import json
from decimal import Decimal
from pathlib import Path

import pytest

from taller_agent.models import CANONICAL, resolve_model
from taller_agent.schemas import (
    DatosPeticion,
    Estado,
    LineaPresupuesto,
    Moto,
    PiezaPedida,
    Presupuesto,
    TipoPeticion,
)
from taller_agent.tools import (
    TOOLS,
    alternativas_pieza_fn,
    armar_presupuesto,
    armar_presupuesto_fn,
    calcular_total,
    calcular_total_fn,
    consultar_catalogo_fn,
    consultar_tiempos_fn,
    extraer_datos_peticion,
    extraer_datos_peticion_fn,
    guardar_borrador_fn,
    intervalo_mantenimiento,
    intervalo_mantenimiento_fn,
)
from taller_agent.verifier import verify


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
    assert len(TOOLS) == 8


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
    assert "## Mano de obra" in markdown and "## Piezas" not in markdown
    assert "| Cambio de aceite | 0.5 | 48 EUR | 24.00 |" in markdown
    assert "Subtotal piezas: 0 EUR" in markdown and "Subtotal mano de obra: 24.00 EUR" in markdown
    assert len(list(tmp_path.iterdir())) == 4


def test_extract_data_from_free_text():
    d = extraer_datos_peticion_fn("Hola, tengo una Yamaha MT-07 del 2021 con 20.000 km y frena mal")
    assert (d.marca, d.modelo, d.modelo_canonico) == ("Yamaha", "MT-07", "Yamaha MT-07")
    assert (d.anio, d.km) == (2021, 20000)


@pytest.mark.parametrize(
    ("text", "km"),
    [("mt07 18000km", 18000), ("mt07 con 20 mil kilometros", 20000), ("mt07 24.500 kms", 24500)],
)
def test_extract_km_formats(text: str, km: int):
    assert extraer_datos_peticion_fn(text).km == km


def test_extract_year_is_not_confused_with_km_or_model():
    d = extraer_datos_peticion_fn("BMW R 1250 GS, 2019, 2000 km")
    assert (d.modelo_canonico, d.anio, d.km) == ("BMW R 1250 GS", 2019, 2000)


def test_extract_missing_data_is_none():
    d = extraer_datos_peticion_fn("quiero una revision de mi honda")
    assert (d.marca, d.modelo, d.modelo_canonico, d.anio, d.km) == ("Honda", None, None, None, None)
    assert extraer_datos_peticion_fn("hola") == DatosPeticion()


def test_interval_for_km_uses_manual_ranges():
    r = intervalo_mantenimiento_fn("mt07", 20000)
    assert r.intervalo == "18000 km" and r.modelo == "Yamaha MT-07"
    assert "revision de suspension" in r.operaciones
    assert any("bujias" in n for n in r.no_necesarias)
    assert any("Pastillas delanteras y traseras" in n for n in r.notas)
    assert r.fuente == "yamaha-mt-07.md#Mantenimiento por kilometraje > 18000 km"


def test_interval_boundaries_and_open_range():
    assert intervalo_mantenimiento_fn("mt07", 17999).intervalo == "12000 km"
    assert intervalo_mantenimiento_fn("mt07", 18000).intervalo == "18000 km"
    assert intervalo_mantenimiento_fn("mt07", 90000).intervalo == "24000 km"


def test_interval_every_model_has_known_operations():
    for model in CANONICAL:
        for km in (1000, 7000, 13000, 19000, 30000):
            r = intervalo_mantenimiento_fn(model, km)
            assert r.intervalo and r.operaciones, (model, km)
            assert all(consultar_tiempos_fn(op, model).horas for op in r.operaciones), (model, km)


def test_interval_out_of_range_and_unknown_model():
    assert intervalo_mantenimiento_fn("mt07", 500).intervalo is None
    assert intervalo_mantenimiento_fn("mt07", 500).mensaje
    assert "Ducati" in intervalo_mantenimiento_fn("Ducati Monster", 5000).mensaje


def test_alternatives_same_family_in_stock():
    r = alternativas_pieza_fn("FRE-PAS-006", "Z650")
    assert [p.ref for p in r.alternativas] == []
    r = alternativas_pieza_fn("ACE-MOT-001", "Z650")
    assert [p.ref for p in r.alternativas] == ["ACE-MOT-004"]


def test_alternatives_invalid_inputs():
    assert alternativas_pieza_fn("XXX-000", "mt07").mensaje
    assert alternativas_pieza_fn("FRE-PAS-001", "Ducati").mensaje


def _passes_c1_c3(model: str, armado, km: int = 19800) -> None:
    marca, _, modelo = model.partition(" ")
    budget = Presupuesto(
        moto=Moto(marca=marca, modelo=modelo, km=km),
        tipo_peticion=TipoPeticion.MANTENIMIENTO,
        lineas=armado.lineas,
        observaciones=armado.observaciones or ["Pendiente de revision."],
        fuentes=["yamaha-mt-07.md#Mantenimiento por kilometraje > 18000 km"],
        **armado.totales.model_dump(),
    )
    verdict = verify("peticion", budget, lambda texto, borrador: [])
    assert verdict.aprobado, verdict.fallos


def test_armar_presupuesto_builds_lines_that_pass_c1_c3_and_c6():
    armado = armar_presupuesto_fn(
        "mt07",
        ["cambio de aceite y filtro", "revision de suspension"],
        [PiezaPedida(ref="FIL-ACE-001"), PiezaPedida(ref="ACE-MOT-001", cantidad=4)],
    )
    oil, suspension, filtro, aceite = armado.lineas
    assert (oil.horas, suspension.horas) == (Decimal("0.5"), Decimal("0.5"))
    assert (filtro.precio_unitario, aceite.cantidad) == (Decimal("6.50"), 4)
    assert armado.totales == calcular_total_fn(armado.lineas)
    assert armado.observaciones == []
    _passes_c1_c3("Yamaha MT-07", armado)


def test_armar_presupuesto_uses_model_specific_hours():
    armado = armar_presupuesto_fn("tmax", ["cambio de aceite y filtro"], [])
    assert armado.lineas[0].horas == Decimal("0.75")


def test_armar_presupuesto_flags_stock_and_suggests_alternatives():
    armado = armar_presupuesto_fn("R 1250 GS", [], [PiezaPedida(ref="FRE-PAS-003")])
    assert armado.lineas[0].ref == "FRE-PAS-003"
    assert "FRE-PAS-003" in armado.observaciones[0] and "stock 0" in armado.observaciones[0]
    _passes_c1_c3("BMW R 1250 GS", armado)
    partial = armar_presupuesto_fn("mt07", [], [PiezaPedida(ref="FRE-PAS-005", cantidad=9)])
    assert "stock 6" in partial.observaciones[0]
    _passes_c1_c3("Yamaha MT-07", partial)


def test_armar_presupuesto_drops_invalid_items_with_notes():
    armado = armar_presupuesto_fn(
        "mt07",
        ["pintura del deposito", "revision de frenos"],
        [PiezaPedida(ref="NOPE-001"), PiezaPedida(ref="FRE-PAS-002")],
    )
    assert [line.descripcion for line in armado.lineas] == ["revision de frenos"]
    text = " ".join(armado.observaciones)
    assert "pintura del deposito" in text and "NOPE-001" in text and "FRE-PAS-002" in text
    _passes_c1_c3("Yamaha MT-07", armado)


def test_armar_presupuesto_unknown_model_is_empty():
    armado = armar_presupuesto_fn("Ducati Monster", ["revision de frenos"], [])
    assert armado.lineas == [] and armado.totales.total == 0 and armado.observaciones


def test_new_tools_are_registered_and_callable():
    names = {t.name for t in TOOLS}
    assert {"extraer_datos_peticion", "intervalo_mantenimiento", "armar_presupuesto"} <= names
    assert "buscar_alternativas" in names
    out = armar_presupuesto.invoke(
        {
            "modelo": "mt07",
            "operaciones": ["revision de frenos"],
            "piezas": [{"ref": "FRE-PAS-001"}],
        }
    )
    assert out["totales"]["total"] == "59.17"
    assert extraer_datos_peticion.invoke({"texto": "mt07 5000 km"})["km"] == 5000
    assert intervalo_mantenimiento.invoke({"modelo": "mt07", "km": 5000})["intervalo"] == "1000 km"
