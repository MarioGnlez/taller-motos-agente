import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import gradio as gr
import pytest

from taller_agent import drafts
from taller_agent.limits import BudgetExceeded
from taller_agent.pipeline import AgentApiError, Intento, VerifiedResult
from taller_agent.schemas import (
    Estado,
    LineaPresupuesto,
    Moto,
    Presupuesto,
    TipoPeticion,
)
from taller_agent.tools import calcular_total_fn
from taller_agent.verifier import Fallo, Veredicto

APP_PATH = Path(__file__).resolve().parents[1] / "app" / "app.py"
spec = importlib.util.spec_from_file_location("taller_app", APP_PATH)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def _budget(tipo=TipoPeticion.MANTENIMIENTO, estado=Estado.PENDIENTE_REVISION) -> Presupuesto:
    lineas = [
        LineaPresupuesto(descripcion="Aceite", ref="X1", cantidad=2, precio_unitario=Decimal("10")),
        LineaPresupuesto(descripcion="Mano de obra", horas=Decimal("1")),
    ]
    totals = calcular_total_fn(lineas)
    return Presupuesto(
        moto=Moto(marca="Yamaha", modelo="MT-07"),
        tipo_peticion=tipo,
        lineas=lineas,
        observaciones=["Revisar frenos"],
        fuentes=["manual"],
        estado=estado,
        **totals.model_dump(),
    )


def _result(presupuesto: Presupuesto, aprobado: bool = True) -> VerifiedResult:
    fallos = [] if aprobado else [Fallo(criterio="C4", detalle="falta algo", correccion="anadelo")]
    veredicto = Veredicto(aprobado=aprobado, fallos=fallos, juez_llamado=True)
    return VerifiedResult(
        presupuesto, [Intento(1, presupuesto, veredicto, "trace-1")], "trace-1", 3, 1000, 2.5
    )


@pytest.fixture
def scores(monkeypatch):
    calls = []
    monkeypatch.setattr(
        app.tracing, "score_human_decision", lambda *a: calls.append(a), raising=True
    )
    monkeypatch.setattr(app.tracing, "flush", lambda: None)
    return calls


def test_formatting():
    p = _budget()
    rows = app.lines_table(p)
    assert rows[0] == ["Aceite", "X1", 2, "10", "0", "20.00"]
    assert rows[1][5] == "48.00"
    assert "Total" in app.totals_text(p)
    assert "Pendiente de revision" in app.status_text(p)


def test_verdict_rows_show_failure_detail():
    result = _result(_budget(), aprobado=False)
    rows = app.verdict_rows(app.build_meta("hola", result))
    by_id = {r[0]: r for r in rows}
    assert len(rows) == 6
    assert by_id["C4"][2] == "falla" and "falta algo" in by_id["C4"][3]
    assert by_id["C1"][2] == "ok"


def test_parse_lines_skips_empty_and_rejects_bad_numbers():
    rows = [["Aceite", "X1", 3, "10,5", "0", ""], ["", "", 1, "0", "0", ""]]
    lineas = app.parse_lines(rows)
    assert len(lineas) == 1 and lineas[0].precio_unitario == Decimal("10.5")
    with pytest.raises(ValueError, match="Fila 1"):
        app.parse_lines([["Aceite", "", "x", "1", "0", ""]])


def test_rate_limiter():
    limiter = app.RateLimiter(maximo=2, ventana=60)
    assert limiter.espera(0) == 0 and limiter.espera(1) == 0
    assert limiter.espera(2) == pytest.approx(58)
    assert limiter.espera(61) == 0


@pytest.mark.parametrize(
    "exc, text",
    [
        (AgentApiError("x"), "llamar al modelo"),
        (BudgetExceeded("x"), "tope"),
        (KeyError(), "inesperado"),
    ],
)
def test_error_messages(exc, text):
    assert text in app.error_message(exc)


def test_submit_saves_draft(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "run_verified", lambda text: _result(_budget(), aprobado=False))
    outcome, message = app.submit_request("peticion", app.RateLimiter(), tmp_path)
    path, presupuesto, meta = outcome
    assert message == "" and path.exists()
    assert meta["intentos"] == 1 and meta["uso"]["tokens"] == 1000
    assert drafts.list_drafts(tmp_path)[0]["estado"] == "pendiente_revision"


def test_submit_errors_do_not_raise(monkeypatch, tmp_path):
    def boom(text):
        raise AgentApiError("sin saldo")

    monkeypatch.setattr(app, "run_verified", boom)
    outcome, message = app.submit_request("peticion", app.RateLimiter(), tmp_path)
    assert outcome is None and "sin saldo" in message
    outcome, message = app.submit_request("  ", app.RateLimiter(), tmp_path)
    assert outcome is None and "Escribe" in message
    limiter = app.RateLimiter(maximo=1)
    limiter.espera()
    assert "espera" in app.submit_request("x", limiter, tmp_path)[1]


def test_out_of_scope_returns_message_without_draft(monkeypatch, tmp_path):
    empty = _budget(TipoPeticion.FUERA_DE_ALCANCE).model_copy(
        update={"lineas": [], "subtotal": 0, "iva": 0, "total": 0}
    )
    monkeypatch.setattr(app, "run_verified", lambda text: _result(empty))
    outcome, message = app.submit_request("pintar coche", app.RateLimiter(), tmp_path)
    assert outcome is None and "no corresponde al taller" in message
    assert drafts.list_drafts(tmp_path) == []


def test_review_approve_and_reject(monkeypatch, tmp_path, scores):
    monkeypatch.setattr(app, "run_verified", lambda text: _result(_budget()))
    (path, _, _), _ = app.submit_request("p", app.RateLimiter(), tmp_path)
    (aprobado, meta), _ = app.review(path, Estado.APROBADO, "ok", [], "")
    assert aprobado.estado == Estado.APROBADO
    assert scores == [("trace-1", "aprobado", "ok")]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["estado"] == "aprobado" and data["meta"]["decision"]["comentario"] == "ok"
    assert data["meta"]["decision"]["fecha"]
    assert "Comentario: ok" in path.with_suffix(".md").read_text(encoding="utf-8")
    app.review(path, Estado.RECHAZADO, "", [], "")
    assert drafts.load_draft(path)[0].estado == Estado.RECHAZADO
    assert scores[-1] == ("trace-1", "rechazado", None)


def test_review_edit_recalculates_totals(monkeypatch, tmp_path, scores):
    monkeypatch.setattr(app, "run_verified", lambda text: _result(_budget()))
    (path, presupuesto, _), _ = app.submit_request("p", app.RateLimiter(), tmp_path)
    rows = app.lines_table(presupuesto)
    rows[0][2] = 1
    (editado, _), _ = app.review(path, Estado.EDITADO, "una unidad", rows, "Nueva nota\n\n")
    assert editado.estado == Estado.EDITADO
    assert editado.observaciones == ["Nueva nota"]
    esperado = calcular_total_fn(editado.lineas)
    assert editado.subtotal == esperado.subtotal == Decimal("58.00")
    assert editado.total == esperado.total
    assert editado.total != presupuesto.total
    bad, message = app.review(path, Estado.EDITADO, "", [["a", "", "z", "1", "0", ""]], "")
    assert bad is None and "Fila 1" in message


def test_review_without_langfuse_does_not_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "run_verified", lambda text: _result(_budget()))
    monkeypatch.setattr(app.tracing, "get_langfuse", lambda: None)
    (path, _, _), _ = app.submit_request("p", app.RateLimiter(), tmp_path)
    assert app.review(path, Estado.APROBADO, "", [], "")[0] is not None
    assert app.review(None, Estado.APROBADO, "", [], "")[0] is None


def test_list_drafts_separates_pending_and_reviewed(tmp_path):
    a = drafts.save_draft(_budget(), {}, tmp_path)
    b = drafts.save_draft(_budget(estado=Estado.NO_VERIFICADO), {}, tmp_path)
    drafts.apply_decision(a, Estado.APROBADO)
    states = {d["nombre"]: d["estado"] for d in drafts.list_drafts(tmp_path)}
    assert states == {a.name: "aprobado", b.name: "no_verificado"}
    assert len(app.drafts_table(tmp_path)) == 2
    (tmp_path / "roto.json").write_text("{", encoding="utf-8")
    assert len(drafts.list_drafts(tmp_path)) == 2


def test_apply_decision_rejects_invalid_state(tmp_path):
    path = drafts.save_draft(_budget(), {}, tmp_path)
    with pytest.raises(ValueError):
        drafts.apply_decision(path, Estado.PENDIENTE_REVISION)


def test_app_builds_without_launching(tmp_path):
    assert isinstance(app.build_app(directorio=tmp_path), gr.Blocks)
