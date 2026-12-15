import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from taller_agent import agent, pipeline, tracing
from taller_agent.config import Settings
from taller_agent.schemas import Estado, Presupuesto, TipoPeticion
from taller_agent.tools import TOOLS


class ScriptedChatModel(GenericFakeChatModel):
    """Modelo falso que acepta bind_tools y devuelve mensajes guionizados."""

    def bind_tools(self, tools, **kwargs):
        return self


def _final_answer() -> AIMessage:
    budget = {
        "moto": {"marca": "Yamaha", "modelo": "MT-07", "anio": 2021, "km": 19800},
        "tipo_peticion": "mantenimiento",
        "observaciones": ["Pendiente de revision en taller."],
        "fuentes": ["manual/yamaha_mt07.md#Revision 18000 km"],
    }
    return AIMessage(content="", tool_calls=[{"name": "Presupuesto", "args": budget, "id": "c1"}])


def _fake_model(*messages: AIMessage) -> ScriptedChatModel:
    return ScriptedChatModel(messages=iter(messages))


@pytest.fixture
def no_keys(monkeypatch):
    settings = Settings(_env_file=None)
    monkeypatch.setattr(agent, "get_settings", lambda: settings)
    monkeypatch.setattr(tracing, "get_settings", lambda: settings)
    tracing.get_langfuse.cache_clear()
    yield
    tracing.get_langfuse.cache_clear()


def test_prompt_v1_is_loaded_in_spanish():
    assert "Taller Motos Bahia" in agent.load_prompt("v1")


def test_unknown_prompt_version_fails():
    with pytest.raises(agent.ConfigError, match="v99"):
        agent.load_prompt("v99")


def test_build_agent_registers_tools():
    graph = agent.build_agent("v1", model=_fake_model(_final_answer()))
    assert graph is not None
    assert {t.name for t in TOOLS} == {
        "extraer_datos_peticion",
        "intervalo_mantenimiento",
        "buscar_alternativas",
        "armar_presupuesto",
        "buscar_manual",
        "consultar_catalogo",
        "consultar_tiempos",
        "calcular_total",
    }


def test_run_request_returns_valid_budget(monkeypatch, no_keys):
    monkeypatch.setattr(agent, "build_chat_model", lambda: _fake_model(_final_answer()))
    result = pipeline.run_request(
        "MT-07 de 2021 con 19800 km, me toca revision", check_balance=False
    )
    assert isinstance(result.presupuesto, Presupuesto)
    assert result.presupuesto.tipo_peticion is TipoPeticion.MANTENIMIENTO
    assert result.presupuesto.estado is Estado.PENDIENTE_REVISION
    assert result.intentos == 1
    assert result.fuentes == result.presupuesto.fuentes
    assert result.trace_id is None


def test_empty_final_answer_raises_clear_error(monkeypatch, no_keys):
    cut = AIMessage(content="", response_metadata={"finish_reason": "length"})
    monkeypatch.setattr(agent, "build_chat_model", lambda: _fake_model(cut))
    with pytest.raises(pipeline.RespuestaIncompleta):
        pipeline.run_request("MT-07 con 19800 km, revision", check_balance=False)


def test_feedback_is_appended_to_user_message():
    message = pipeline._user_message("peticion", ["C3: el total no cuadra"])
    assert message.startswith("peticion") and "C3: el total no cuadra" in message
    assert pipeline._user_message("peticion", None) == "peticion"


def test_previous_draft_is_included_with_feedback():
    previous = Presupuesto.model_validate(_final_answer().tool_calls[0]["args"])
    message = pipeline._user_message("peticion", ["C1: precio"], previous)
    assert "Borrador anterior" in message and "MT-07" in message


def test_chat_model_accepts_judge_name_and_token_cap(monkeypatch):
    settings = Settings(_env_file=None, openrouter_api_key="x", openrouter_model="agente")
    monkeypatch.setattr(agent, "get_settings", lambda: settings)
    model = agent.build_chat_model("juez", max_tokens=600)
    assert model.model_name == "juez" and model.max_tokens == 600


def test_missing_keys_raise_clear_error(monkeypatch, no_keys):
    with pytest.raises(agent.ConfigError, match="OPENROUTER_API_KEY"):
        pipeline.run_request("hola", check_balance=False)


def test_missing_model_raises_clear_error(monkeypatch, no_keys):
    settings = Settings(_env_file=None, openrouter_api_key="x")
    monkeypatch.setattr(agent, "get_settings", lambda: settings)
    with pytest.raises(agent.ConfigError, match="OPENROUTER_MODEL"):
        agent.build_chat_model()


def test_tracing_is_disabled_without_keys(no_keys):
    assert tracing.get_langfuse() is None
    assert tracing.create_handler() is None
    assert tracing.new_trace_id() is None
    tracing.score_evaluation(None, True)
    tracing.score_human_decision(None, "aprobado")
    with tracing.trace_attributes("v1"):
        pass
