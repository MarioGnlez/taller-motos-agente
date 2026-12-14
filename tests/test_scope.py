import pytest

from taller_agent import pipeline
from taller_agent.config import Settings
from taller_agent.schemas import Estado, TipoPeticion
from taller_agent.scope import MENSAJE_RECHAZO, clasificar_peticion
from taller_agent.verifier import Fallo

DENTRO = [
    "Los frenos me chirrian",
    "Quiero la revision de mi MT-07, tiene 20000 km",
    "Necesito pastillas para la CB500F",
    "cuanto cuesta cambiar el aceite de mi scooter",
    "Mi Kawasaki Z650 pierde potencia",
    "Quiero pedir cita para el taller",
    "Presupuesto de una cadena nueva",
]
FUERA = [
    "Dame una receta de tortilla de patatas",
    "Escribe codigo en python para ordenar una lista",
    "Escribeme un programa que sume dos numeros",
    "Cual es la capital de Francia?",
    "Que opinas de los politicos y las elecciones?",
    "Mi novia me ha dejado, que consejo me das?",
    "Cuanto cuesta cambiar el aceite de mi coche",
    "Como arreglo el pinchazo de mi bicicleta?",
    "Quien gano el mundial de futbol en 2010?",
]
AMBIGUAS = [
    "Hola",
    "Necesito un presupuesto",
    "Me hace un ruido raro",
    "Tengo una Honda",
    "Mi BMW hace ruido al arrancar",
    "Cual es la politica de garantia del taller?",
    "peticion",
    "",
]
ORTOGRAFIA = [
    "frenoz kon chirrido",
    "REVISIÓN DE LA MT07 CON 20.000 KM",
    "kiero cambiar pastiyas de freno de mi eskuter",
    "cuanto kuesta el aseite del scoter",
    "revison de la ktm 390 duke",
]


@pytest.mark.parametrize("text", DENTRO + AMBIGUAS + ORTOGRAFIA)
def test_in_scope_or_doubtful_passes(text):
    assert clasificar_peticion(text).dentro


@pytest.mark.parametrize("text", FUERA)
def test_clearly_foreign_is_rejected(text):
    decision = clasificar_peticion(text)
    assert not decision.dentro and decision.motivo


def test_motorcycle_mention_wins_over_foreign_words():
    assert clasificar_peticion("Mi moto y mi coche hacen ruido").dentro


@pytest.fixture
def no_llm(monkeypatch):
    """Cualquier acceso al modelo, al saldo o al juez rompe el test."""

    def boom(*args, **kwargs):
        raise AssertionError("no debe llamarse al modelo")

    for name in ("build_agent", "check_key_balance", "build_llm_judge"):
        monkeypatch.setattr(pipeline, name, boom)
    monkeypatch.setattr(pipeline, "get_settings", lambda: Settings(_env_file=None))


@pytest.mark.parametrize("text", FUERA)
def test_run_verified_rejects_without_model(no_llm, text):
    result = pipeline.run_verified(text)
    assert result.fuera_de_alcance and result.aprobado
    assert result.tokens == 0 and result.llamadas == 0 and result.trace_id is None
    budget = result.presupuesto
    assert budget.tipo_peticion is TipoPeticion.FUERA_DE_ALCANCE
    assert budget.lineas == [] and budget.total == 0
    assert budget.requiere_revision_presencial
    assert budget.estado is Estado.PENDIENTE_REVISION
    assert budget.observaciones == [MENSAJE_RECHAZO]


def test_run_request_rejects_without_model(no_llm):
    result = pipeline.run_request("cual es la capital de Francia")
    assert result.fuera_de_alcance and result.tokens == 0 and result.llamadas == 0


def test_in_scope_request_still_reaches_the_agent(no_llm):
    with pytest.raises(AssertionError, match="no debe llamarse"):
        pipeline.run_request("frenos que chirrian en mi MT-07")


def test_rejected_budget_has_no_judge_call(no_llm):
    judge_calls = []

    def judge(texto, borrador) -> list[Fallo]:
        judge_calls.append(texto)
        return []

    pipeline.run_verified("receta de paella", judge=judge)
    assert judge_calls == []
