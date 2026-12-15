from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from taller_agent import agent, context, pipeline, tracing
from taller_agent.config import Settings
from taller_agent.context import analizar, construir_contexto, normalizar_borrador
from taller_agent.llm_cache import SQLiteCache
from taller_agent.ratelimit import DailyCounter, RequestGate
from taller_agent.schemas import (
    FragmentoManual,
    LineaPresupuesto,
    Moto,
    Presupuesto,
    ResultadoManual,
    TipoPeticion,
)
from taller_agent.tools import armar_presupuesto_fn, intervalo_mantenimiento_fn
from taller_agent.verifier import estado_por_criterio
from test_agent import ScriptedChatModel

MANTENIMIENTO = "Mi MT-07 tiene 19800 km y me toca la revision"
TMAX = "la tmax tiene 12000 km y toca el mantenimiento, cuanto cuesta?"
AVERIA = "mi MT-07 hace un chirrido en los frenos y no se por que"


@pytest.fixture(autouse=True)
def no_embeddings(monkeypatch):
    """El manual semantico carga un modelo de embeddings: aqui se sustituye por un fragmento."""
    fragment = FragmentoManual(
        texto="Revisar pastillas y discos.",
        fuente="yamaha-mt-07.md",
        modelo="Yamaha MT-07",
        seccion="Sintomas frecuentes > Frenos que chirrian",
    )
    monkeypatch.setattr(
        context, "buscar_manual_fn", lambda *a, **k: ResultadoManual(fragmentos=[fragment])
    )


@pytest.mark.parametrize(
    ("text", "tipo"),
    [
        (MANTENIMIENTO, "mantenimiento"),
        (AVERIA, "averia"),
        ("tenemos pastillas traseras para la z650? precio?", "consulta_pieza"),
        ("MT-07 con 18000 km, me toca revision y chirrian los frenos", "combinada"),
        ("la TMAX vibra a partir de 90 km/h", "averia"),
        ("hola, que tal", "otro"),
    ],
)
def test_request_type_is_deduced_by_rules(text, tipo):
    assert analizar(text).tipo == tipo


def test_km_per_hour_is_not_mileage_and_pcx_alias_resolves():
    assert analizar("la TMAX vibra a 90 km/h").datos.km is None
    assert analizar("pcx 24mil km toca revision").datos.modelo_canonico == "Honda PCX 125"


def test_maintenance_context_has_interval_parts_totals_and_stock_notices():
    ctx = construir_contexto(TMAX)
    assert "mantenimiento" in ctx and "Intervalo del manual: 12000 km" in ctx
    assert "ACE-MOT-004" in ctx  # bidon de 4 L para 3,9 L de aceite
    assert "Aviso de stock: FIL-AIR-002" in ctx
    assert "Totales: subtotal" in ctx
    assert "Fragmentos" not in ctx and "[" not in ctx.split("Totales")[0].replace("[]", "")


def test_symptom_context_adds_reference_operation_and_manual_fragments():
    ctx = construir_contexto(AVERIA)
    assert "Operacion de referencia del sintoma: revision de frenos" in ctx
    assert "[yamaha-mt-07.md#Sintomas frecuentes > Frenos que chirrian]" in ctx


def test_combined_context_does_not_repeat_operations():
    ctx = construir_contexto("MT-07 con 18000 km, me toca revision y chirrian los frenos")
    assert ctx.count('"descripcion":"revision de frenos"') == 1


def test_piece_query_proposes_the_single_candidate_without_labour():
    ctx = construir_contexto("pastillas traseras para la z650, hay?")
    assert "FRE-PAS-006" in ctx and "stock 0" in ctx
    assert '"horas"' not in ctx


def test_unknown_model_and_missing_km_are_reported():
    assert "no esta en el catalogo" in construir_contexto("ducati monster 12000 km revision")
    assert "Falta el kilometraje" in construir_contexto("Mi Z650 necesita la revision")


def _wrong_budget():
    lineas = [
        LineaPresupuesto(descripcion="cambio de aceite y filtro", horas=Decimal("9")),
        LineaPresupuesto(
            descripcion="Filtro de aire para MT-07",
            ref="FIL-AIR-001",
            cantidad=9,
            precio_unitario=Decimal("1"),
        ),
    ]
    return Presupuesto(
        moto=Moto(marca="Yamaha", modelo="MT-07"),
        tipo_peticion=TipoPeticion.MANTENIMIENTO,
        lineas=lineas,
        total=Decimal("1"),
        estado="no_verificado",
    )


def test_normalizer_fixes_prices_hours_totals_and_stock_notice():
    fixed = normalizar_borrador(_wrong_budget())
    assert fixed.lineas[0].horas == Decimal("0.5")
    assert fixed.lineas[1].precio_unitario == Decimal("19.50")
    assert (fixed.subtotal, fixed.iva, fixed.total) == (
        Decimal("199.50"),
        Decimal("41.90"),
        Decimal("241.40"),
    )
    assert any("FIL-AIR-001" in o and "stock" in o for o in fixed.observaciones)
    assert fixed.estado.value == "pendiente_revision"
    assert normalizar_borrador(fixed) == fixed


def test_normalizer_leaves_unknown_models_alone():
    unknown = Presupuesto(
        moto=Moto(marca="Ducati", modelo="Monster"), tipo_peticion=TipoPeticion.FUERA_DE_ALCANCE
    )
    assert normalizar_borrador(unknown) == unknown


# --- Llamadas al modelo por peticion, con un modelo falso que las cuenta ---


class CountingModel(ScriptedChatModel):
    calls: int = 0
    seen: list = []

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        self.seen = messages
        return super()._generate(messages, stop, run_manager, **kwargs)


class CountingJudge:
    def __init__(self):
        self.calls = 0

    def __call__(self, texto, borrador):
        self.calls += 1
        return []


def _draft(texto, drop=None) -> AIMessage:
    """Respuesta final del agente copiando la propuesta del contexto (sin herramientas)."""
    a = analizar(texto)
    d = a.datos
    ops = [o for o in intervalo_mantenimiento_fn(d.modelo_canonico, d.km).operaciones if o != drop]
    armado = armar_presupuesto_fn(
        d.modelo_canonico, ops, context._parts_for(d.modelo_canonico, ops)
    )
    budget = Presupuesto(
        moto=Moto(marca=d.marca, modelo=d.modelo, km=d.km),
        tipo_peticion=TipoPeticion.MANTENIMIENTO,
        lineas=armado.lineas,
        observaciones=["Pendiente de revision en taller.", *armado.observaciones],
        fuentes=["yamaha-mt-07.md#Mantenimiento por kilometraje"],
        **armado.totales.model_dump(),
    )
    args = budget.model_dump(mode="json")
    return AIMessage(content="", tool_calls=[{"name": "Presupuesto", "args": args, "id": "c1"}])


@pytest.fixture
def run(monkeypatch):
    settings = Settings(_env_file=None, judge_mode="auto")
    for module in (agent, tracing):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    monkeypatch.setattr(pipeline, "get_settings", lambda: settings)
    tracing.get_langfuse.cache_clear()

    def go(text, model, judge=None, mode="auto"):
        settings.judge_mode = mode
        monkeypatch.setattr(agent, "build_chat_model", lambda: model)
        return pipeline.run_verified(text, judge=judge or CountingJudge(), check_balance=False)

    yield go
    tracing.get_langfuse.cache_clear()


def test_normal_request_takes_one_agent_call_and_no_judge(run):
    model, judge = CountingModel(messages=iter([_draft(MANTENIMIENTO)])), CountingJudge()
    result = run(MANTENIMIENTO, model, judge)
    assert result.aprobado and len(result.intentos) == 1
    assert model.calls == 1 and judge.calls == 0 and result.llamadas == 1
    first = next(m for m in model.seen if isinstance(m, HumanMessage))
    assert "Contexto precalculado" in first.content and "Intervalo del manual" in first.content
    assert MANTENIMIENTO in first.content
    estados = estado_por_criterio(result.intentos[0].veredicto)
    assert estados["C4"] == estados["C5"] == "ok"


def test_out_of_scope_request_makes_no_calls(run):
    model, judge = CountingModel(messages=iter([])), CountingJudge()
    result = run("dame una receta de paella", model, judge)
    assert result.fuera_de_alcance and model.calls == 0 and judge.calls == 0


def test_missing_operation_is_fixed_in_code_without_calling_the_judge(run):
    answers = iter([_draft(MANTENIMIENTO, drop="revision de bateria"), _draft(MANTENIMIENTO)])
    model, judge = CountingModel(messages=answers), CountingJudge()
    result = run(MANTENIMIENTO, model, judge)
    first = result.intentos[0].veredicto
    assert not first.aprobado and "revision de bateria" in first.fallos[0].detalle
    assert result.aprobado and model.calls == 2 and judge.calls == 0
    retry = next(m for m in model.seen if isinstance(m, HumanMessage))
    assert "revision de bateria" in retry.content and "Borrador anterior" in retry.content


def test_judge_modes(run):
    def attempt(text, mode):
        judge = CountingJudge()
        result = run(text, CountingModel(messages=iter([_draft(MANTENIMIENTO)])), judge, mode)
        return judge.calls, result

    assert attempt(MANTENIMIENTO, "auto")[0] == 0
    assert attempt(MANTENIMIENTO, "siempre")[0] == 1
    assert attempt(MANTENIMIENTO, "nunca")[0] == 0
    # Con sintoma el caso es ambiguo: auto llama al juez, nunca no lo llama y no evalua C4/C5.
    ambiguous = f"{MANTENIMIENTO} y ademas chirrian los frenos"
    assert attempt(ambiguous, "auto")[0] == 1
    calls, result = attempt(ambiguous, "nunca")
    assert calls == 0
    assert estado_por_criterio(result.intentos[0].veredicto)["C4"] == "no evaluado"


def test_identical_request_is_served_from_the_cache_without_a_real_call(run, tmp_path):
    counter = DailyCounter(tmp_path / "uso.json")
    gate = RequestGate(600, 40, counter)
    cache = SQLiteCache(tmp_path / "llm.sqlite")
    # El segundo iterador vacio rompe el test si el modelo llega a llamarse otra vez.
    first = CountingModel(messages=iter([_draft(MANTENIMIENTO)]), cache=cache, rate_limiter=gate)
    one = run(MANTENIMIENTO, first)
    assert first.calls == 1 and counter.used() == 1 and one.llamadas == 1
    second = CountingModel(messages=iter([]), cache=cache, rate_limiter=gate)
    two = run(MANTENIMIENTO, second)
    assert second.calls == 0 and counter.used() == 1
    assert two.llamadas == 0 and two.tokens == 0
    assert two.presupuesto == one.presupuesto


def test_normalizar_borrador_quita_marca_repetida_y_cliente_none():
    from taller_agent.context import _limpiar_identidad
    from taller_agent.schemas import Moto, Presupuesto, TipoPeticion

    p = Presupuesto(
        moto=Moto(marca="Yamaha", modelo="Yamaha MT-07"),
        tipo_peticion=TipoPeticion.MANTENIMIENTO,
        cliente="None",
    )
    limpio = _limpiar_identidad(p)
    assert limpio.moto.modelo == "MT-07" and limpio.cliente is None
