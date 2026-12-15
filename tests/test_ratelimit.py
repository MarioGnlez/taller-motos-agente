import json
from datetime import date

import httpx
import openai
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_openai import ChatOpenAI

from taller_agent import agent, ratelimit
from taller_agent.config import Settings
from taller_agent.limits import BudgetExceeded, RunGuard
from taller_agent.llm_cache import SQLiteCache
from taller_agent.ratelimit import DailyCounter, DailyLimitReached, RequestGate


class Clock:
    def __init__(self):
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _gate(tmp_path, per_minute=12, cap=40, clock=None, today=None):
    clock = clock or Clock()
    counter = DailyCounter(tmp_path / "uso.json", today=today or (lambda: date(2026, 1, 1)))
    return RequestGate(per_minute, cap, counter, clock=clock, sleep=clock.sleep), clock


def _rate_error(headers=None, body=None, message="Rate limit exceeded"):
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(429, headers=headers or {}, request=request)
    return openai.RateLimitError(message, response=response, body=body)


def test_bucket_allows_burst_then_waits(tmp_path):
    gate, clock = _gate(tmp_path, per_minute=12)
    for _ in range(12):
        gate.acquire()
    assert clock.slept == []
    gate.acquire()
    assert clock.slept == [pytest.approx(5.0)]  # 12 por minuto: una ficha cada 5 s
    assert gate.counter.used() == 13


def test_bucket_refills_with_time(tmp_path):
    gate, clock = _gate(tmp_path, per_minute=6)
    for _ in range(6):
        gate.acquire()
    clock.now += 10
    gate.acquire()
    assert clock.slept == []
    assert gate.acquire(blocking=False) is False


def test_daily_cap_raises_before_the_call_in_spanish(tmp_path):
    gate, _ = _gate(tmp_path, cap=2)
    gate.acquire()
    gate.acquire()
    with pytest.raises(DailyLimitReached, match="tope diario") as info:
        gate.acquire()
    assert isinstance(info.value, BudgetExceeded)
    assert gate.counter.used() == 2


def test_counter_persists_and_resets_on_a_new_day(tmp_path):
    day = [date(2026, 1, 1)]
    path = tmp_path / "sub" / "uso.json"
    counter = DailyCounter(path, today=lambda: day[0])
    counter.increment()
    counter.increment()
    assert DailyCounter(path, today=lambda: day[0]).used() == 2
    assert json.loads(path.read_text(encoding="utf-8")) == {"fecha": "2026-01-01", "peticiones": 2}
    day[0] = date(2026, 1, 2)
    assert counter.used() == 0
    assert counter.increment() == 1


def test_corrupt_counter_file_restarts(tmp_path):
    path = tmp_path / "uso.json"
    path.write_text("no es json", encoding="utf-8")
    assert DailyCounter(path).used() == 0


def test_retry_waits_for_retry_after_and_counts_each_attempt(tmp_path):
    gate, clock = _gate(tmp_path)
    attempts = []

    def call():
        attempts.append(1)
        if len(attempts) < 3:
            raise _rate_error(headers={"retry-after": "7"})
        return "ok"

    gate.acquire()  # la primera la hace LangChain antes de _generate
    assert ratelimit.call_with_429_retry(call, gate, clock.sleep) == "ok"
    assert clock.slept == [7.0, 7.0]
    assert gate.counter.used() == 3


def test_retry_uses_exponential_backoff_without_header_and_stops_at_two_retries(tmp_path):
    gate, clock = _gate(tmp_path)
    attempts = []

    def call():
        attempts.append(1)
        raise _rate_error()

    with pytest.raises(openai.RateLimitError):
        ratelimit.call_with_429_retry(call, gate, clock.sleep)
    assert len(attempts) == 3
    assert clock.slept == [2.0, 4.0]


def test_daily_429_is_not_retried_and_exhausts_the_counter(tmp_path):
    gate, clock = _gate(tmp_path, cap=40)
    attempts = []
    body = {"message": "Rate limit exceeded: free-models-per-day", "code": 429}

    def call():
        attempts.append(1)
        raise _rate_error(body=body)

    with pytest.raises(DailyLimitReached, match="limite diario"):
        ratelimit.call_with_429_retry(call, gate, clock.sleep)
    assert len(attempts) == 1 and clock.slept == []
    assert gate.counter.used() == 40
    with pytest.raises(DailyLimitReached):
        gate.acquire()


def test_unknown_429_counts_as_per_minute_and_long_waits_are_not_taken():
    assert not ratelimit.is_daily_limit(_rate_error(body={"message": "algo raro"}))
    assert ratelimit.is_daily_limit(_rate_error(message="daily limit reached"))
    assert ratelimit.wait_for_429(_rate_error(headers={"retry-after": "600"}), 0) is None
    assert ratelimit.wait_for_429(_rate_error(headers={"retry-after-ms": "1500"}), 0) == 1.5


def test_get_gate_reads_settings_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DAILY_REQUEST_CAP", "7")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "5")
    ratelimit.get_gate.cache_clear()
    gate = ratelimit.get_gate()
    assert (gate.daily_cap, gate.capacity) == (7, 5)
    assert gate.counter.path.parent == tmp_path / "cache"
    assert ratelimit.get_gate() is gate


class _CountingChat(GenericFakeChatModel):
    calls: int = 0

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        return super()._generate(messages, stop, run_manager, **kwargs)


def _answers(n=5):
    return iter(
        AIMessage(
            content=f"r{i}",
            usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
        )
        for i in range(n)
    )


def test_cache_hit_does_not_use_the_gate_nor_real_usage(tmp_path):
    gate, _ = _gate(tmp_path)
    model = _CountingChat(messages=_answers(), cache=SQLiteCache(tmp_path / "c.sqlite"))
    model.rate_limiter = gate
    first, second = RunGuard(), RunGuard()
    one = model.invoke([HumanMessage("hola")], config={"callbacks": [first]})
    two = model.invoke([HumanMessage("hola")], config={"callbacks": [second]})
    assert one.content == two.content == "r0"
    assert model.calls == 1
    assert gate.counter.used() == 1
    assert (first.real_calls, first.tokens) == (1, 5)
    assert (second.real_calls, second.cache_hits, second.tokens) == (0, 1, 0)
    model.invoke([HumanMessage("otra")], config={"callbacks": [RunGuard()]})
    assert model.calls == 2 and gate.counter.used() == 2


def test_cache_survives_a_new_connection_and_distinguishes_models(tmp_path):
    path = tmp_path / "c.sqlite"
    model = _CountingChat(messages=_answers(), cache=SQLiteCache(path))
    model.invoke([HumanMessage("hola")])
    again = _CountingChat(messages=_answers(), cache=SQLiteCache(path))
    assert again.invoke([HumanMessage("hola")]).content == "r0"
    assert again.calls == 0


def test_cache_keeps_structured_tool_calls(tmp_path):
    call = {"name": "Presupuesto", "args": {"a": 1}, "id": "c1"}
    cache = SQLiteCache(tmp_path / "c.sqlite")
    model = _CountingChat(messages=iter([AIMessage(content="", tool_calls=[call])]), cache=cache)
    model.invoke([HumanMessage("x")])
    hit = _CountingChat(messages=iter([]), cache=cache).invoke([HumanMessage("x")])
    assert hit.tool_calls[0]["args"] == {"a": 1} and hit.response_metadata["cache_hit"]


def test_cache_ignores_responses_cut_by_max_tokens(tmp_path):
    from langchain_core.outputs import ChatGeneration

    cache = SQLiteCache(tmp_path / "c.sqlite")
    cut = ChatGeneration(message=AIMessage(content=""), generation_info={"finish_reason": "length"})
    cache.update("p", "llm", [cut])
    assert cache.lookup("p", "llm") is None


def test_build_chat_model_wires_endpoint_cache_and_limiter(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None,
        openrouter_api_key="k",
        openrouter_model="m",
        llm_base_url="http://localhost:1234/v1",
        llm_cache=True,
        cache_dir=tmp_path,
    )
    monkeypatch.setattr(agent, "get_settings", lambda: settings)
    model = agent.build_chat_model()
    assert model.openai_api_base == "http://localhost:1234/v1"
    assert model.max_retries == 0
    assert model.rate_limiter is ratelimit.get_gate()
    assert isinstance(model.cache, SQLiteCache)


def test_chat_model_retries_429_through_the_gate(monkeypatch, tmp_path):
    gate, clock = _gate(tmp_path)
    monkeypatch.setattr(ratelimit.time, "sleep", clock.sleep)
    attempts = []

    def flaky(self, *args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise _rate_error(headers={"retry-after": "3"})
        return GenericFakeChatModel(messages=iter([AIMessage(content="hecho")]))._generate(
            [HumanMessage("x")]
        )

    monkeypatch.setattr(ChatOpenAI, "_generate", flaky)
    model = agent.RetryingChatOpenAI(model="m", api_key="k", max_retries=0, rate_limiter=gate)
    assert model.invoke([HumanMessage("x")]).content == "hecho"
    assert len(attempts) == 2 and clock.slept[-1] == 3.0
    assert gate.counter.used() == 2
