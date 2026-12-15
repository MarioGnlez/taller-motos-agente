from decimal import Decimal

import pytest

from taller_agent import pipeline, tracing
from taller_agent.config import Settings
from taller_agent.limits import BudgetExceeded, RunGuard
from taller_agent.pipeline import RunResult
from taller_agent.schemas import (
    Estado,
    LineaPresupuesto,
    Moto,
    Presupuesto,
    TipoPeticion,
)
from taller_agent.tools import calcular_total_fn, consultar_tiempos_fn, intervalo_mantenimiento_fn
from taller_agent.verifier import (
    Fallo,
    check_c1,
    check_c2,
    check_c3,
    check_c4_c5_en_codigo,
    check_c6,
    estado_por_criterio,
    verify,
)


def _budget(lineas=None, modelo="MT-07", observaciones=None, **extra) -> Presupuesto:
    lineas = lineas or [
        LineaPresupuesto(descripcion="cambio de aceite y filtro", horas=Decimal("0.5")),
        LineaPresupuesto(
            descripcion="Filtro de aceite", ref="FIL-ACE-001", precio_unitario=Decimal("6.50")
        ),
    ]
    totals = calcular_total_fn(lineas)
    data = {
        "moto": Moto(marca="Yamaha", modelo=modelo, km=19800),
        "tipo_peticion": TipoPeticion.MANTENIMIENTO,
        "lineas": lineas,
        "observaciones": observaciones or ["Pendiente de revision en taller."],
        "fuentes": ["manual/yamaha_mt07.md#Revision 18000 km"],
        **totals.model_dump(),
    }
    return Presupuesto(**{**data, **extra})


class FakeJudge:
    def __init__(self, fallos=None):
        self.fallos = fallos or []
        self.calls = 0

    def __call__(self, texto, borrador):
        self.calls += 1
        return self.fallos


def _c4(detalle="Falta cambiar el filtro de aire."):
    return Fallo(criterio="C4", detalle=detalle, correccion="Anade la operacion.")


def test_valid_budget_passes_deterministic_criteria():
    p = _budget()
    assert check_c1(p) == check_c2(p) == check_c3(p) == check_c6(p) == []


def test_c1_wrong_price_names_line_and_correct_value():
    line = LineaPresupuesto(descripcion="Filtro", ref="FIL-ACE-001", precio_unitario=Decimal("9"))
    (fallo,) = check_c1(_budget([line]))
    assert fallo.criterio == "C1"
    assert "Linea 1" in fallo.detalle and "6.50" in fallo.detalle
    assert "6.50" in fallo.correccion


def test_c1_incompatible_piece():
    line = LineaPresupuesto(
        descripcion="Aceite", ref="ACE-MOT-003", precio_unitario=Decimal("12.5")
    )
    (fallo,) = check_c1(_budget([line]))
    assert "no es compatible" in fallo.detalle


def test_c1_unknown_ref_and_unknown_model():
    line = LineaPresupuesto(descripcion="X", ref="NOPE-001", precio_unitario=Decimal("1"))
    assert "no existe" in check_c1(_budget([line]))[0].detalle
    (fallo,) = check_c1(_budget(modelo="Zontes 125"))
    assert "no esta en el catalogo" in fallo.detalle


def test_c2_wrong_hours_and_unknown_operation():
    wrong = LineaPresupuesto(descripcion="cambio de aceite y filtro", horas=Decimal("2"))
    (fallo,) = check_c2(_budget([wrong]))
    assert "tiempos.csv indica 0.5" in fallo.detalle
    unknown = LineaPresupuesto(descripcion="tuning del escape", horas=Decimal("1"))
    assert "no esta en tiempos.csv" in check_c2(_budget([unknown]))[0].detalle


def test_c2_uses_model_specific_hours():
    line = LineaPresupuesto(descripcion="cambio de kit de cadena", horas=Decimal("1.25"))
    assert check_c2(_budget([line])) == []


def test_c3_wrong_total():
    p = _budget(total=Decimal("1"))
    (fallo,) = check_c3(p)
    assert "total 1" in fallo.detalle and str(calcular_total_fn(p.lineas).total) in fallo.correccion


def test_c6_missing_stock_warning():
    line = LineaPresupuesto(
        descripcion="Filtro de aire", ref="FIL-AIR-002", precio_unitario=Decimal("34")
    )
    p = _budget([line], modelo="TMAX 560")
    (fallo,) = check_c6(p)
    assert "sin stock" in fallo.detalle and "FIL-AIR-002" in fallo.correccion
    warned = p.model_copy(update={"observaciones": ["FIL-AIR-002 sin stock, hay que pedirla."]})
    assert check_c6(warned) == []


def test_c6_incomplete_format():
    p = _budget(fuentes=[], estado=Estado.APROBADO)
    (fallo,) = check_c6(p)
    assert "estado debe ser pendiente_revision" in fallo.detalle
    assert "fuentes esta vacio" in fallo.detalle


def test_judge_not_called_when_deterministic_fail():
    judge = FakeJudge()
    veredicto = verify("peticion", _budget(total=Decimal("1")), judge)
    assert not veredicto.aprobado and not veredicto.juez_llamado
    assert judge.calls == 0
    assert estado_por_criterio(veredicto)["C4"] == "no evaluado"


def test_judge_without_verdict_leaves_c4_c5_unevaluated():
    veredicto = verify("peticion", _budget(), lambda texto, borrador: None, "siempre")
    assert veredicto.aprobado and not veredicto.juez_llamado
    assert estado_por_criterio(veredicto)["C4"] == "no evaluado"


def test_judge_approves_and_fails():
    ok = verify("peticion", _budget(), FakeJudge())
    assert ok.aprobado and ok.juez_llamado
    assert set(estado_por_criterio(ok).values()) == {"ok"}
    bad = verify("peticion", _budget(), FakeJudge([_c4()]))
    assert not bad.aprobado and estado_por_criterio(bad)["C4"] == "falla"


@pytest.fixture
def scripted(monkeypatch):
    """Sustituye run_request por una version sin LLM que devuelve borradores guionizados."""
    settings = Settings(_env_file=None)
    monkeypatch.setattr(pipeline, "get_settings", lambda: settings)
    monkeypatch.setattr(tracing, "get_settings", lambda: settings)
    tracing.get_langfuse.cache_clear()
    scores = []
    monkeypatch.setattr(
        tracing, "score_evaluation", lambda trace, ok, detalle=None: scores.append((trace, ok))
    )
    state = {"drafts": [], "calls": [], "tokens": 1000}

    def fake_run_request(text, version="v1", feedback=None, intento=1, **kwargs):
        state["calls"].append({"intento": intento, "feedback": feedback, **kwargs})
        draft = state["drafts"].pop(0)
        if isinstance(draft, Exception):
            raise draft
        kwargs["shared"].tokens += state["tokens"]
        kwargs["shared"].llm_calls += 1
        return RunResult(draft, intento, draft.fuentes, f"t{intento}")

    monkeypatch.setattr(pipeline, "run_request", fake_run_request)
    state["scores"] = scores
    yield state
    tracing.get_langfuse.cache_clear()


def test_loop_first_fails_second_passes(scripted):
    scripted["drafts"] = [_budget(total=Decimal("1")), _budget()]
    result = pipeline.run_verified("peticion", judge=FakeJudge(), check_balance=False)
    assert result.aprobado and len(result.intentos) == 2
    assert result.presupuesto.estado is Estado.PENDIENTE_REVISION
    assert result.trace_id == "t2"
    assert scripted["scores"] == [("t1", False), ("t2", True)]
    retry = scripted["calls"][1]
    assert retry["intento"] == 2 and "C3" in retry["feedback"][0]
    assert retry["borrador_anterior"].total == Decimal("1")
    assert result.tokens == 2000 and result.llamadas == 2


def test_loop_gives_up_after_two_retries(scripted):
    scripted["drafts"] = [_budget(total=Decimal(i)) for i in (1, 2, 3)]
    result = pipeline.run_verified("peticion", judge=FakeJudge(), check_balance=False)
    assert not result.aprobado and len(result.intentos) == 3
    assert result.presupuesto.estado is Estado.NO_VERIFICADO
    assert any("Sin verificar, C3" in o for o in result.presupuesto.observaciones)
    assert scripted["drafts"] == []


def test_loop_zero_retries(scripted):
    scripted["drafts"] = [_budget(total=Decimal(1))]
    result = pipeline.run_verified(
        "peticion", max_reintentos=0, judge=FakeJudge(), check_balance=False
    )
    assert len(result.intentos) == 1 and result.presupuesto.estado is Estado.NO_VERIFICADO


def test_judge_failure_triggers_retry(scripted):
    scripted["drafts"] = [_budget(), _budget(), _budget()]
    judge = FakeJudge([_c4()])
    result = pipeline.run_verified("peticion", judge=judge, check_balance=False)
    assert len(result.intentos) == 3 and judge.calls == 3


def test_budget_exceeded_is_not_retried(scripted):
    scripted["drafts"] = [BudgetExceeded("tope"), _budget()]
    with pytest.raises(BudgetExceeded):
        pipeline.run_verified("peticion", judge=FakeJudge(), check_balance=False)
    assert len(scripted["calls"]) == 1


def test_request_token_cap_stops_retries(scripted, monkeypatch):
    settings = Settings(_env_file=None, max_tokens_per_request=1500)
    monkeypatch.setattr(pipeline, "get_settings", lambda: settings)
    scripted["tokens"] = 1000
    scripted["drafts"] = [_budget(total=Decimal(i)) for i in (1, 2, 3)]
    result = pipeline.run_verified("peticion", judge=FakeJudge(), check_balance=False)
    assert len(result.intentos) == 2
    assert result.presupuesto.estado is Estado.NO_VERIFICADO


def test_shared_guard_is_a_run_guard_with_request_limits():
    limits = pipeline._request_limits(2)
    assert limits.max_tokens_per_run == Settings(_env_file=None).max_tokens_per_request
    assert RunGuard(limits).limits.max_llm_calls == 3 * (Settings(_env_file=None).max_llm_calls + 1)


def test_c4_in_code_flags_missing_interval_operations_without_the_judge():
    text = "Mi MT-07 tiene 19800 km y me toca la revision"
    complete = [
        LineaPresupuesto(descripcion=op, horas=consultar_tiempos_fn(op, "MT-07").horas)
        for op in intervalo_mantenimiento_fn("MT-07", 19800).operaciones
    ]
    draft = _budget(lineas=complete)
    assert check_c4_c5_en_codigo(text, draft) == (True, [])
    short = _budget(lineas=complete[:-1])
    resolved, fallos = check_c4_c5_en_codigo(text, short)
    assert resolved and fallos[0].criterio == "C4" and complete[-1].descripcion in fallos[0].detalle
    judge = FakeJudge()
    assert not verify(text, short, judge, "auto").aprobado and judge.calls == 0


def test_c4_in_code_defers_ambiguous_cases_to_the_judge():
    text = "Mi MT-07 tiene 19800 km, toca revision y chirria el freno"
    assert check_c4_c5_en_codigo(text, _budget()) == (False, [])
    assert check_c4_c5_en_codigo("revision de mi moto", _budget()) == (False, [])


def test_judge_is_not_called_again_while_deterministic_failures_persist():
    judge = FakeJudge()
    bad = _budget(total=Decimal("1"))
    for _ in range(3):
        assert not verify("peticion", bad, judge, "siempre").aprobado
    assert judge.calls == 0
