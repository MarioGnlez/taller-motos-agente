import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import gradio as gr
import pytest

from taller_agent import drafts, triage
from taller_agent.limits import BudgetExceeded
from taller_agent.pipeline import AgentApiError, Intento, VerifiedResult
from taller_agent.ratelimit import DailyLimitReached
from taller_agent.schemas import (
    Estado,
    LineaPresupuesto,
    Moto,
    Presupuesto,
    TipoPeticion,
)
from taller_agent.tools import calcular_total_fn, separar_lineas, suma_importes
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


def test_tables_separate_parts_and_labor():
    p = _budget()
    assert app.pieces_table(p) == [["X1", "Aceite", 2, "10", "20.00"]]
    assert app.labor_table(p) == [["Mano de obra", "1", "48", "48.00"]]
    text = app.totals_text(p)
    assert "Subtotal piezas | 20.00 EUR" in text and "Subtotal mano de obra | 48.00 EUR" in text
    assert "IVA (21 %)" in text and f"**{p.total} EUR**" in text
    assert "Pendiente de revision" in app.header_html(p, {})


def test_mixed_line_is_split_and_totals_match():
    lineas = [
        LineaPresupuesto(
            descripcion="Pastillas", ref="P1", precio_unitario=Decimal("20"), horas=Decimal("0.5")
        ),
        LineaPresupuesto(descripcion="Sin nada"),
    ]
    totals = calcular_total_fn(lineas)
    p = _budget().model_copy(update={"lineas": lineas, **totals.model_dump()})
    assert [r[1] for r in app.pieces_table(p)] == ["Pastillas", "Sin nada"]
    assert app.labor_table(p) == [["Pastillas", "0.5", "48", "24.00"]]
    piezas, operaciones = separar_lineas(lineas)
    assert suma_importes(piezas) + suma_importes(operaciones) == totals.subtotal


def test_header_shows_demo_mark_and_escapes():
    p = _budget().model_copy(update={"observaciones": ["<b>x</b>"]})
    out = app.header_html(p, {"demo": True})
    assert "demostracion" in out and "&lt;b&gt;" in out and "Requiere revision presencial" in out


def test_verdict_rows_show_failure_detail():
    result = _result(_budget(), aprobado=False)
    rows = app.verdict_rows(app.build_meta("hola", result))
    by_id = {r[0]: r for r in rows}
    assert len(rows) == 6
    assert by_id["C4"][2] == "falla" and "falta algo" in by_id["C4"][3]
    assert by_id["C1"][2] == "ok"


def test_parse_lines_skips_empty_and_rejects_bad_numbers():
    piezas = [["X1", "Aceite", 3, "10,5", ""], ["", "", 1, "0", ""]]
    operaciones = [["Revision", "1,5", "48", ""], ["", "", "", ""]]
    lineas = app.parse_lines(piezas, operaciones)
    assert len(lineas) == 2
    assert lineas[0].precio_unitario == Decimal("10.5") and lineas[0].ref == "X1"
    assert lineas[1].horas == Decimal("1.5") and lineas[1].ref is None
    with pytest.raises(ValueError, match="Pieza 1"):
        app.parse_lines([["", "Aceite", "x", "1", ""]], [])
    with pytest.raises(ValueError, match="Mano de obra 1"):
        app.parse_lines([], [["Revision", "0", "48", ""]])


@pytest.mark.parametrize(
    "texto, tipo",
    [
        ("Podeis pintarme el deposito de mi coche?", "ajena"),
        ("me chirrian los frenos", "falta_modelo"),
        ("Tengo una Yamaha y quiero la revision", "falta_modelo"),
        ("Mi Yamaha MT-07 necesita la revision", "falta_km"),
        ("Mi Yamaha MT-07 de 2021", "falta_motivo"),
        ("Mi Yamaha MT-07 tiene 20000 km, que le toca de mantenimiento?", "listo"),
        ("Teneis pastillas de freno para una Honda CB500F?", "listo"),
    ],
)
def test_triage_first_reply(texto, tipo):
    assert triage.reglas("", texto).tipo == tipo


def test_triage_accumulates_context_and_asks_concretely():
    primero = triage.reglas("", "me chirrian los frenos")
    assert "marca y el modelo" in primero.mensaje
    segundo = triage.reglas(primero.texto, "es una Honda CB500F")
    assert segundo.tipo == "listo" and "Honda CB500F" in segundo.mensaje
    assert "chirrian" in segundo.texto and "CB500F" in segundo.texto
    km = triage.reglas("", "Mi MT-07 necesita la revision")
    assert km.tipo == "falta_km" and "kilometros" in km.mensaje
    assert triage.reglas(km.texto, "19.800").tipo == "listo"
    assert triage.reglas(km.texto, "19800").tipo == "listo"


def test_triage_off_topic_does_not_pollute_context():
    previo = "mi MT-07 necesita la revision"
    resultado = triage.reglas(previo, "dame una receta de paella")
    assert resultado.tipo == "ajena" and resultado.texto == previo
    assert "solo atiendo" in resultado.mensaje.lower()


def test_chat_summary_is_natural_language():
    p = _budget().model_copy(update={"observaciones": ["Aviso de stock: X1 sin stock."]})
    texto = app.chat_summary(p, {"aprobado_evaluador": False})
    assert "Yamaha MT-07" in texto and f"{p.total} EUR" in texto
    assert "Aceite" in texto and "mano de obra" in texto
    assert "stock" in texto and "borrador no vinculante" in texto and "mecanico" in texto
    assert "evaluador" in texto


def test_rate_limiter():
    limiter = app.RateLimiter(maximo=2, ventana=60)
    assert limiter.espera(0) == 0 and limiter.espera(1) == 0
    assert limiter.espera(2) == pytest.approx(58)
    assert limiter.espera(61) == 0


@pytest.mark.parametrize(
    "exc, text",
    [
        (AgentApiError("x"), "consultar al modelo"),
        (DailyLimitReached("x"), "limite diario"),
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
    (aprobado, meta), _ = app.review(path, Estado.APROBADO, "ok", [], [], "")
    assert aprobado.estado == Estado.APROBADO
    assert scores == [("trace-1", "aprobado", "ok")]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["estado"] == "aprobado" and data["meta"]["decision"]["comentario"] == "ok"
    assert data["meta"]["decision"]["fecha"]
    assert "Comentario: ok" in path.with_suffix(".md").read_text(encoding="utf-8")
    app.review(path, Estado.RECHAZADO, "", [], [], "")
    assert drafts.load_draft(path)[0].estado == Estado.RECHAZADO
    assert scores[-1] == ("trace-1", "rechazado", None)


def test_review_edit_recalculates_totals(monkeypatch, tmp_path, scores):
    monkeypatch.setattr(app, "run_verified", lambda text: _result(_budget()))
    (path, presupuesto, _), _ = app.submit_request("p", app.RateLimiter(), tmp_path)
    piezas, obra = app.pieces_table(presupuesto), app.labor_table(presupuesto)
    piezas[0][2] = 1
    (editado, _), _ = app.review(path, Estado.EDITADO, "una unidad", piezas, obra, "Nueva nota\n\n")
    assert editado.estado == Estado.EDITADO
    assert editado.observaciones == ["Nueva nota"]
    esperado = calcular_total_fn(editado.lineas)
    assert editado.subtotal == esperado.subtotal == Decimal("58.00")
    assert editado.total == esperado.total
    assert editado.total != presupuesto.total
    bad, message = app.review(path, Estado.EDITADO, "", [["", "a", "z", "1", ""]], [], "")
    assert bad is None and "Pieza 1" in message


def test_review_without_langfuse_does_not_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "run_verified", lambda text: _result(_budget()))
    monkeypatch.setattr(app.tracing, "get_langfuse", lambda: None)
    (path, _, _), _ = app.submit_request("p", app.RateLimiter(), tmp_path)
    assert app.review(path, Estado.APROBADO, "", [], [], "")[0] is not None
    assert app.review(None, Estado.APROBADO, "", [], [], "")[0] is None


def test_list_drafts_separates_pending_and_reviewed(tmp_path):
    a = drafts.save_draft(_budget(), {}, tmp_path)
    b = drafts.save_draft(_budget(estado=Estado.NO_VERIFICADO), {}, tmp_path)
    drafts.apply_decision(a, Estado.APROBADO)
    states = {d["nombre"]: d["estado"] for d in drafts.list_drafts(tmp_path)}
    assert states == {a.name: "aprobado", b.name: "no_verificado"}
    assert len(app.drafts_table(tmp_path)) == 2
    assert [r[0] for r in app.drafts_table(tmp_path, "Aprobados")] == ["Aprobado"]
    assert [r[0] for r in app.drafts_table(tmp_path, "Pendientes")] == ["Pendiente (sin verificar)"]
    (tmp_path / "roto.json").write_text("{", encoding="utf-8")
    assert len(drafts.list_drafts(tmp_path)) == 2


def test_apply_decision_rejects_invalid_state(tmp_path):
    path = drafts.save_draft(_budget(), {}, tmp_path)
    with pytest.raises(ValueError):
        drafts.apply_decision(path, Estado.PENDIENTE_REVISION)


def test_app_builds_without_launching(tmp_path):
    assert isinstance(app.build_app(directorio=tmp_path), gr.Blocks)


def test_demo_drafts_are_marked(tmp_path):
    from taller_agent import demo

    demo.seed_demo(tmp_path)
    rows = app.drafts_table(tmp_path)
    assert rows and all(r[5] == "demo" for r in rows)
    assert {r[0] for r in rows} >= {"Pendiente", "Aprobado", "Editado", "Rechazado"}


def _chat_handler(tmp_path, monkeypatch, run):
    monkeypatch.setattr(app, "run_verified", run)
    demo = app.build_app(app.RateLimiter(), tmp_path)
    fn = next(f for f in demo.fns.values() if getattr(f.fn, "__name__", "") == "on_message")
    return fn.fn


def test_chat_flow_with_fake_pipeline(monkeypatch, tmp_path):
    handler = _chat_handler(tmp_path, monkeypatch, lambda text: _result(_budget()))
    pasos = list(handler("Mi Yamaha MT-07 tiene 20000 km, que le toca?", [], {"texto": ""}))
    assert len(pasos) == 3
    assert "te puedo ayudar" in pasos[0][0][1]["content"] and len(pasos[0][0]) == 2
    assert "Preparando" in pasos[1][0][2]["content"]
    final = pasos[-1]
    assert "borrador no vinculante" in final[0][2]["content"]
    assert final[3] == app.NUEVA_CONVERSACION and final[4].endswith(".json")
    assert len(drafts.list_drafts(tmp_path)) == 1


def test_chat_asks_for_missing_data_without_calling_the_model(monkeypatch, tmp_path):
    def nunca(text):
        raise AssertionError("no debe llamar al modelo")

    handler = _chat_handler(tmp_path, monkeypatch, nunca)
    pasos = list(handler("me chirrian los frenos", [], {"texto": ""}))
    assert len(pasos) == 1 and "marca y el modelo" in pasos[0][0][1]["content"]
    estado = pasos[0][3]
    pasos = list(handler("es una Honda CB500F", pasos[0][0], estado))
    assert "te puedo ayudar" in pasos[0][0][3]["content"]


def test_chat_shows_api_errors_in_clear_spanish(monkeypatch, tmp_path):
    def falla(text):
        raise AgentApiError("429 rate limit")

    handler = _chat_handler(tmp_path, monkeypatch, falla)
    pasos = list(handler("Mi Yamaha MT-07 tiene 20000 km, revision", [], {"texto": ""}))
    ultimo = pasos[-1][0][-1]["content"]
    assert "No he podido consultar al modelo" in ultimo and "Traceback" not in ultimo
    assert drafts.list_drafts(tmp_path) == []


def test_client_card_hides_internal_details_and_shows_labor():
    p = _budget()
    card = app.tarjeta_cliente_html(p)
    assert "Mano de obra" in card and "Total" in card and "En revisión por el taller" in card
    assert "Aprobar" not in card and "C1" not in card and "evaluador" not in card.lower()


def test_workshop_stats_count_by_state():
    filas = [{"estado": "pendiente_revision"}, {"estado": "no_verificado"}, {"estado": "aprobado"}]
    out = app.stats_html(filas)
    assert ">2</b><span>Por revisar" in out and ">1</b><span>Aprobados" in out


def test_chat_summary_ignores_observations_that_only_mention_stock():
    p = _budget().model_copy(update={"observaciones": ["No hay avisos de stock."]})
    assert "Ojo con el stock" not in app.chat_summary(p, {})
    p = p.model_copy(update={"observaciones": ["Aviso de stock: X1 tiene stock 0."]})
    assert "Ojo con el stock" in app.chat_summary(p, {})
