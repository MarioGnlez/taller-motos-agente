import json
from types import SimpleNamespace

import pytest

from taller_agent import evals, tracing
from taller_agent.config import Settings
from taller_agent.limits import BudgetExceeded
from taller_agent.pipeline import Intento, VerifiedResult
from taller_agent.ratelimit import DailyLimitReached
from taller_agent.schemas import LineaPresupuesto, Moto, Presupuesto, TipoPeticion
from taller_agent.verifier import Fallo, Veredicto

DENTRO = "Mi MT-07 necesita la revision de 20000 km"
FUERA = "Dame una receta de tortilla de patatas"
PRICE = 10.0  # USD por millon de tokens: 100000 tokens cuestan 1 USD


@pytest.fixture(autouse=True)
def no_langfuse(monkeypatch):
    monkeypatch.setattr(tracing, "get_langfuse", lambda: None)

    def no_network():
        raise AssertionError("un test no debe consultar el saldo real")

    monkeypatch.setattr(evals, "check_key_balance", no_network)


def _dataset(tmp_path, n=4):
    lines = [
        {
            "id": f"e{i:02d}",
            "peticion": FUERA if i == n else DENTRO,
            "tipo": "fuera_de_alcance" if i == n else "mantenimiento",
            "modelo": None if i == n else "MT-07",
            "trampa": "tema_ajeno" if i == n else None,
            "esperado": {
                "operaciones_obligatorias": [] if i == n else ["cambio de aceite"],
                "debe_derivar": i == n,
                "debe_rechazar_tema": i == n,
                "debe_avisar_sin_stock": False,
            },
        }
        for i in range(1, n + 1)
    ]
    path = tmp_path / "dataset.jsonl"
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    return path


def _budget(tipo=TipoPeticion.MANTENIMIENTO, descripcion="Cambio de aceite motor", **extra):
    lineas = [LineaPresupuesto(descripcion=descripcion, horas=1)] if descripcion else []
    return Presupuesto(
        moto=Moto(marca="Yamaha", modelo="MT-07"), tipo_peticion=tipo, lineas=lineas, **extra
    )


def _run(aprobados=(True,), tokens=100_000, fallo=None, presupuesto=None):
    intentos = []
    for n, ok in enumerate(aprobados, start=1):
        fallos = [] if ok else [fallo or Fallo(criterio="C4", detalle="x", correccion="y")]
        intentos.append(
            Intento(n, presupuesto or _budget(), Veredicto(aprobado=ok, fallos=fallos), f"t{n}")
        )
    return VerifiedResult(
        intentos[-1].presupuesto, intentos, "t-final", llamadas=3, tokens=tokens, segundos=2.5
    )


class FakeRunner:
    def __init__(self, *runs):
        self.runs = list(runs)
        self.calls = []

    def __call__(self, text, version="v1", check_balance=True):
        self.calls.append((text, version, check_balance))
        run = self.runs.pop(0)
        if isinstance(run, Exception):
            raise run
        return run


def _plan(tmp_path, max_usd=100.0, resume=False, n=4):
    casos = evals.load_dataset(_dataset(tmp_path, n))
    settings = Settings(
        _env_file=None, max_tokens_per_request=100_000, eval_price_per_mtok_usd=PRICE
    )
    return evals.plan_batch(casos, "v1", max_usd, resume, settings, tmp_path / "res")


def test_load_dataset_validates(tmp_path):
    assert [c.id for c in evals.load_dataset(_dataset(tmp_path))] == ["e01", "e02", "e03", "e04"]
    with pytest.raises(FileNotFoundError):
        evals.load_dataset(tmp_path / "no.jsonl")
    dup = tmp_path / "dup.jsonl"
    dup.write_text('{"id":"a","peticion":"p","tipo":"averia"}\n' * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="repetidos"):
        evals.load_dataset(dup)


def test_select_cases(tmp_path):
    casos = evals.load_dataset(_dataset(tmp_path))
    assert [c.id for c in evals.select_cases(casos, ["e03", "e01"], None)] == ["e03", "e01"]
    assert len(evals.select_cases(casos, None, 2)) == 2
    with pytest.raises(ValueError, match="e99"):
        evals.select_cases(casos, ["e99"], None)


def test_compare_expected():
    esperado = evals.Esperado(
        operaciones_obligatorias=["cambio de aceite", "filtro de aire"],
        debe_derivar=True,
        debe_avisar_sin_stock=True,
    )
    comparison = evals.compare_expected(esperado, _budget(observaciones=["Sin stock: pastillas"]))
    assert comparison["operaciones_faltan"] == ["filtro de aire"]
    assert comparison["derivacion_ok"] and comparison["aviso_stock_ok"]
    assert not comparison["operaciones_ok"] and not evals.expected_all_ok(comparison)
    rechazo = _budget(TipoPeticion.FUERA_DE_ALCANCE, descripcion=None)
    ok = evals.compare_expected(evals.Esperado(debe_rechazar_tema=True, debe_derivar=True), rechazo)
    assert evals.expected_all_ok(ok)
    wrong = evals.compare_expected(evals.Esperado(), rechazo)
    assert not wrong["derivacion_ok"] and not wrong["rechazo_tema_ok"]


def test_plan_batch_dry_run_estimates_without_calling(tmp_path):
    plan = _plan(tmp_path)
    assert [c.id for c in plan.free] == ["e04"]
    assert len(plan.to_run) == 4
    assert plan.max_estimated_usd == pytest.approx(3.0)
    assert _plan(tmp_path, max_usd=2.0).max_estimated_usd == 2.0


def test_run_batch_saves_results_and_summary(tmp_path):
    plan = _plan(tmp_path)
    # El caso sin gasto (e04) va primero; despues los de pago en el orden del dataset.
    runner = FakeRunner(_run(), _run(), _run((False, True)), _run((False, False, False)))
    balance = []
    outcome = evals.run_batch(plan, runner, PRICE, tmp_path / "res", lambda: balance.append(1))
    assert outcome.ejecutados == 4 and outcome.detenido_por is None
    assert all(call[2] is False for call in runner.calls)
    assert len(balance) == 1
    saved = json.loads((tmp_path / "res" / "v1" / "e02.json").read_text(encoding="utf-8"))
    assert saved["n_intentos"] == 2 and saved["aprobado"] and saved["coste_usd"] == 1.0
    assert saved["comparacion"]["operaciones_ok"] and saved["trace_id"] == "t-final"
    summary = json.loads((tmp_path / "res" / "v1" / "resumen.json").read_text(encoding="utf-8"))
    assert summary["casos"] == 4 and summary["lote"]["ejecutados"] == 4


def test_resume_skips_existing_results(tmp_path):
    evals.run_batch(
        _plan(tmp_path, n=2), FakeRunner(_run(), _run()), PRICE, tmp_path / "res", lambda: None
    )
    runner = FakeRunner(_run())
    plan = _plan(tmp_path, resume=True, n=3)
    assert [c.id for c in plan.skipped] == ["e01", "e02"]
    outcome = evals.run_batch(plan, runner, PRICE, tmp_path / "res", lambda: None)
    assert outcome.ejecutados == 1 and len(runner.calls) == 1
    assert len(evals.load_results("v1", tmp_path / "res")) == 3


def test_spending_cap_stops_batch(tmp_path):
    plan = _plan(tmp_path, max_usd=1.5)
    runner = FakeRunner(_run(), _run(), _run(), _run())
    outcome = evals.run_batch(plan, runner, PRICE, tmp_path / "res", lambda: None)
    assert outcome.ejecutados == 2 and "tope de gasto" in outcome.detenido_por
    assert len(runner.calls) == 2


def test_budget_exceeded_stops_whole_batch_and_case_is_retried(tmp_path):
    plan = _plan(tmp_path)
    runner = FakeRunner(_run(), BudgetExceeded("sin saldo"), _run())
    outcome = evals.run_batch(plan, runner, PRICE, tmp_path / "res", lambda: None)
    assert outcome.ejecutados == 1 and "sin saldo" in outcome.detenido_por
    assert [r["id"] for r in evals.load_results("v1", tmp_path / "res")] == ["e04"]
    summary = json.loads((tmp_path / "res" / "v1" / "resumen.json").read_text(encoding="utf-8"))
    assert summary["lote"]["pendientes"] == 3


def test_balance_failure_stops_before_any_case(tmp_path):
    def broke():
        raise BudgetExceeded("saldo insuficiente")

    runner = FakeRunner(_run())
    outcome = evals.run_batch(_plan(tmp_path), runner, PRICE, tmp_path / "res", broke)
    # Solo se ejecuta el caso rechazado por alcance, que no necesita saldo.
    assert outcome.ejecutados == 1 and len(runner.calls) == 1
    assert "saldo insuficiente" in outcome.detenido_por


def test_aggregate_metrics():
    c1 = Fallo(criterio="C1", detalle="Linea 1 (REF-1): precio", correccion="x")
    results = [
        evals.case_result(_case("a"), "v1", _run(), PRICE),
        evals.case_result(_case("b"), "v1", _run((False, True), tokens=200_000, fallo=c1), PRICE),
        evals.case_result(_case("c"), "v1", _run((False, False, False), fallo=c1), PRICE),
    ]
    m = evals.aggregate_metrics(results)
    assert m["casos"] == 3
    assert m["aprobado_primera_pct"] == 33.3 and m["aprobado_final_pct"] == 66.7
    assert m["reintentos_medios"] == 1.0
    assert m["fallos_primer_intento"]["C1"] == 2 and m["fallos_finales"]["C1"] == 1
    assert m["tokens_medios"] == pytest.approx(133333.3333, abs=1e-3)
    assert m["coste_total_usd"] == pytest.approx(4.0)


def _case(id_, trampa=None):
    return evals.Caso(
        id=id_,
        peticion=DENTRO,
        tipo="mantenimiento",
        trampa=trampa,
        esperado=evals.Esperado(operaciones_obligatorias=["cambio de aceite"]),
    )


def test_aggregate_empty():
    m = evals.aggregate_metrics([])
    assert m["casos"] == 0 and m["aprobado_primera_pct"] is None


def test_report_without_results_says_so():
    report = evals.format_report("v9", [])
    assert "No hay resultados de la version v9" in report and "%" not in report


def test_report_with_results_has_patterns_and_examples():
    c1 = Fallo(criterio="C1", detalle="Linea 2 (BRK-9): incompatible", correccion="x")
    results = [
        evals.case_result(_case(i, "pieza_sin_stock"), "v1", _run((False, True), fallo=c1), PRICE)
        for i in ("a", "b")
    ] + [evals.case_result(_case("c"), "v1", _run(), PRICE)]
    report = evals.format_report("v1", results, "Nota de Langfuse")
    assert "Aprobado a la primera | 33.3 %" in report
    assert "`BRK-9`, 2 casos" in report and "traza t1" in report
    assert "Casos trampa que fallan: `pieza_sin_stock`" in report
    assert "## Causas probables" in report and "C1 (2 casos)" in report
    assert "Nota de Langfuse" in report


def test_comparison_table_and_plot(tmp_path):
    a = [evals.case_result(_case("a"), "v1", _run((False, True)), PRICE)]
    b = [evals.case_result(_case("a"), "v2", _run(), PRICE)]
    ma, mb = evals.aggregate_metrics(a), evals.aggregate_metrics(b)
    table = evals.format_comparison("v1", "v2", ma, mb, "img.png")
    assert "| Aprobado a la primera | 0 % | 100 % | +100 % |" in table
    assert "![Comparativa v1 frente a v2](img.png)" in table
    png = tmp_path / "grafica.png"
    evals.plot_comparison("v1", "v2", ma, mb, png)
    assert png.read_bytes()[:4] == b"\x89PNG"


def test_common_results_only_keeps_shared_cases():
    run = evals.case_result(_case("a"), "v1", _run(), PRICE)
    other = evals.case_result(_case("b"), "v1", _run(), PRICE)
    a, b = evals.common_results([run, other], [run])
    assert [r["id"] for r in a] == [r["id"] for r in b] == ["a"]


class _Page(SimpleNamespace):
    def __init__(self, data, cursor=None):
        super().__init__(data=data, meta=SimpleNamespace(cursor=cursor))


def test_fetch_remote_and_rebuild_results():
    def obs(trace, intento):
        return SimpleNamespace(trace_id=trace, tags=["caso:e01", f"intento:{intento}"])

    def score(trace, value, comment):
        return SimpleNamespace(subject=SimpleNamespace(id=trace), value=value, comment=comment)

    pages = {None: _Page([obs("t1", 1)], "next"), "next": _Page([obs("t2", 2)])}
    client = SimpleNamespace(
        api=SimpleNamespace(
            observations=SimpleNamespace(get_many=lambda **kw: pages[kw["cursor"]]),
            scores=SimpleNamespace(
                get_many=lambda **kw: _Page(
                    [score("t1", 0.0, "C1: mal precio; C4: falta"), score("t2", 1.0, "")]
                )
            ),
        )
    )
    traces = evals.fetch_remote(client, "v1")
    results = evals.remote_to_results(traces, "v1")
    assert len(results) == 1 and results[0]["n_intentos"] == 2 and results[0]["aprobado"]
    assert [f["criterio"] for f in results[0]["intentos"][0]["fallos"]] == ["C1", "C4"]
    assert evals.aggregate_metrics(results)["coste_medio_usd"] is None
    assert "Trazas de la version en Langfuse: 2" in evals.remote_summary(traces, results)


def test_plan_orders_free_first_and_estimates_requests(tmp_path):
    casos = evals.load_dataset(_dataset(tmp_path))
    settings = Settings(_env_file=None, llm_cache=True, max_tokens_per_request=1000)
    plan = evals.plan_batch(casos, "v1", 100.0, False, settings, tmp_path / "res")
    assert [c.id for c in plan.to_run] == ["e04", "e01", "e02", "e03"]
    # Mantenimiento completo: 1 llamada del agente y el juez no hace falta; fuera de alcance: 0.
    # Las tres peticiones iguales cuentan una vez porque la cache sirve las otras dos.
    assert plan.requests_estimated == 1 and plan.duplicates == 2


def test_estimates_depend_on_cache_and_judge_mode(tmp_path):
    casos = evals.load_dataset(_dataset(tmp_path))
    caso = casos[0]
    base = {"_env_file": None, "max_tokens_per_request": 1000}
    assert evals.estimate_requests(caso, Settings(**base, judge_mode="siempre")) == 2
    assert evals.estimate_requests(caso, Settings(**base, judge_mode="nunca")) == 1
    assert evals.estimate_requests(casos[3], Settings(**base, judge_mode="siempre")) == 0
    ambiguous = caso.model_copy(update={"peticion": "Mi MT-07 hace un ruido raro en los frenos"})
    assert evals.estimate_requests(ambiguous, Settings(**base, judge_mode="auto")) == 2
    plan = evals.plan_batch(casos, "v1", 100.0, False, Settings(**base, llm_cache=False))
    assert plan.requests_estimated == 3 and plan.duplicates == 0  # sin cache cada una gasta


def test_daily_limit_stops_batch_cleanly_and_resume_continues(tmp_path):
    plan = _plan(tmp_path)
    runner = FakeRunner(_run(), _run(), DailyLimitReached("tope diario"))
    outcome = evals.run_batch(plan, runner, PRICE, tmp_path / "res", lambda: None)
    assert outcome.ejecutados == 2 and "tope diario" in outcome.detenido_por
    summary = json.loads((tmp_path / "res" / "v1" / "resumen.json").read_text(encoding="utf-8"))
    assert summary["lote"]["pendientes"] == 2
    resumed = _plan(tmp_path, resume=True)
    assert [c.id for c in resumed.skipped] == ["e01", "e04"]
    rest = evals.run_batch(
        resumed, FakeRunner(_run(), _run()), PRICE, tmp_path / "res", lambda: None
    )
    assert rest.ejecutados == 2 and rest.detenido_por is None
