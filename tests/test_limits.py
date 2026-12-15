import logging

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from taller_agent import agent, limits, pipeline, tracing
from taller_agent.config import Settings
from taller_agent.limits import BudgetExceeded, Limits, RunGuard, check_key_balance
from test_agent import ScriptedChatModel, _final_answer

SECRET = "sk-or-SECRETO-123"


class LoopingModel(ScriptedChatModel):
    """Pide siempre otra herramienta, sin llegar nunca a la respuesta final."""


def _looping_messages(usage: dict | None = None):
    n = 0
    while True:
        n += 1
        yield AIMessage(
            content="",
            tool_calls=[{"name": "calcular_total", "args": {}, "id": f"c{n}"}],
            usage_metadata=usage,
        )


def _looping_model(usage: dict | None = None) -> LoopingModel:
    return LoopingModel(messages=_looping_messages(usage))


@pytest.fixture
def settings(monkeypatch):
    s = Settings(_env_file=None, openrouter_api_key=SECRET, openrouter_model="m")
    for module in (agent, tracing, pipeline, limits):
        monkeypatch.setattr(module, "get_settings", lambda s=s: s, raising=False)
    tracing.get_langfuse.cache_clear()
    yield s
    tracing.get_langfuse.cache_clear()


def _run(monkeypatch, model, **kwargs):
    monkeypatch.setattr(agent, "build_chat_model", lambda: model)
    return pipeline.run_request("hola", check_balance=False, **kwargs)


def test_infinite_tool_loop_is_cut_by_llm_call_limit(monkeypatch, settings):
    settings.max_llm_calls = 4
    settings.max_steps = 500
    model = _looping_model()
    with pytest.raises(BudgetExceeded, match="llamadas al modelo"):
        _run(monkeypatch, model)


def test_infinite_tool_loop_is_cut_by_recursion_limit(monkeypatch, settings):
    settings.max_llm_calls = 1000
    settings.max_steps = 8
    with pytest.raises(BudgetExceeded, match="tope de pasos"):
        _run(monkeypatch, _looping_model())


def test_token_limit_uses_usage_metadata(monkeypatch, settings):
    settings.max_tokens_per_run = 250
    usage = {"input_tokens": 90, "output_tokens": 10, "total_tokens": 100}
    with pytest.raises(BudgetExceeded, match="tokens"):
        _run(monkeypatch, _looping_model(usage))


def test_tokens_are_estimated_without_usage():
    guard = RunGuard(Limits(30, 15, 120, 100))
    guard.on_chat_model_start({}, [["x" * 300]])
    guard.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=AIMessage(content="y" * 300))]])
    )
    assert guard.tokens >= 200
    with pytest.raises(BudgetExceeded, match="tokens"):
        guard.on_chat_model_start({}, [["hola"]])


def test_time_limit_with_injected_clock():
    now = [0.0]
    guard = RunGuard(Limits(30, 15, 120, 10**6), clock=lambda: now[0])
    guard.on_chat_model_start({}, [["hola"]])
    now[0] = 121
    with pytest.raises(BudgetExceeded, match="tiempo"):
        guard.on_tool_start({}, "x")
    with pytest.raises(BudgetExceeded, match="tiempo"):
        guard.on_chat_model_start({}, [["hola"]])


def _mock_get(monkeypatch, *, payload=None, error=None, status=200):
    def fake_get(url, headers=None, timeout=None):
        if error:
            raise error
        request = httpx.Request("GET", url)
        return httpx.Response(status, json=payload, request=request)

    monkeypatch.setattr(httpx, "get", fake_get)


def test_balance_sufficient(monkeypatch, settings):
    _mock_get(monkeypatch, payload={"data": {"limit_remaining": 5.0}})
    assert check_key_balance() == 5.0


def test_balance_from_effective_budget(monkeypatch, settings):
    _mock_get(monkeypatch, payload={"data": {"effective_budget": {"remaining_usd": 2}}})
    assert check_key_balance() == 2.0


def test_balance_low_blocks(monkeypatch, settings):
    _mock_get(monkeypatch, payload={"data": {"limit_remaining": 0.1}})
    with pytest.raises(BudgetExceeded, match="Saldo insuficiente"):
        check_key_balance()


def test_balance_is_skipped_with_only_free_models(monkeypatch, settings):
    settings.openrouter_model = "google/gemma-4-31b-it:free"
    settings.openrouter_judge_model = "openrouter/free"
    _mock_get(monkeypatch, payload={"data": {"limit_remaining": 0}})
    assert check_key_balance() is None


def test_balance_is_checked_if_the_judge_is_paid(monkeypatch, settings):
    settings.openrouter_model = "google/gemma-4-31b-it:free"
    settings.openrouter_judge_model = "anthropic/claude-haiku-5.5"
    _mock_get(monkeypatch, payload={"data": {"limit_remaining": 0}})
    with pytest.raises(BudgetExceeded, match="Saldo insuficiente"):
        check_key_balance()


def test_balance_without_limit_is_allowed(monkeypatch, settings):
    _mock_get(monkeypatch, payload={"data": {"limit_remaining": None}})
    assert check_key_balance() is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"error": httpx.ConnectError(f"fallo con {SECRET}")},
        {"payload": {}, "status": 500},
        {"payload": {"data": {"limit_remaining": "abc"}}},
    ],
)
def test_balance_fails_closed_and_hides_key(monkeypatch, settings, caplog, kwargs):
    _mock_get(monkeypatch, **kwargs)
    with caplog.at_level(logging.DEBUG), pytest.raises(BudgetExceeded) as info:
        check_key_balance()
    assert SECRET not in str(info.value)
    assert SECRET not in caplog.text
    assert info.value.__cause__ is None


def test_run_request_checks_balance_first(monkeypatch, settings):
    _mock_get(monkeypatch, payload={"data": {"limit_remaining": 0.0}})
    monkeypatch.setattr(agent, "build_chat_model", lambda: pytest.fail("no debe construirse"))
    with pytest.raises(BudgetExceeded):
        pipeline.run_request("hola")


def test_run_request_reports_usage(monkeypatch, settings):
    result = _run(monkeypatch, ScriptedChatModel(messages=iter([_final_answer()])))
    assert result.llamadas == 1
    assert result.tokens > 0
    assert result.segundos >= 0


def test_balance_is_cached_for_a_few_minutes(monkeypatch, settings):
    calls = []
    clock = [1000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: clock[0])

    def fake_get(url, headers=None, timeout=None):
        calls.append(url)
        request = httpx.Request("GET", url)
        return httpx.Response(200, json={"data": {"limit_remaining": 5.0}}, request=request)

    monkeypatch.setattr(httpx, "get", fake_get)
    assert check_key_balance() == 5.0 and check_key_balance() == 5.0
    assert calls == ["https://openrouter.ai/api/v1/key"]
    clock[0] += limits.BALANCE_TTL_S + 1
    check_key_balance()
    assert len(calls) == 2


def test_balance_is_skipped_for_other_endpoints(settings):
    settings.llm_base_url = "http://localhost:8000/v1"
    assert check_key_balance() is None  # httpx.get fallaria el test (conftest)


def test_balance_only_trusts_the_openrouter_host(settings):
    assert limits._is_openrouter("https://openrouter.ai/api/v1")
    assert not limits._is_openrouter("https://openrouter.ai.evil.example/v1")
    assert not limits._is_openrouter("http://localhost:11434/v1")
