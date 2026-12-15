"""Aislamiento comun: ningun test usa la red, la cache real ni el contador diario real."""

import httpx
import pytest

from taller_agent import limits, llm_cache, ratelimit


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch, tmp_path):
    # Las variables de entorno mandan sobre .env: contador y cache van a un directorio temporal.
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("LLM_CACHE", "false")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "600")
    monkeypatch.setenv("DAILY_REQUEST_CAP", "1000")
    monkeypatch.setenv("JUDGE_MODE", "auto")
    monkeypatch.setenv("TRIAGE_MODE", "reglas")
    monkeypatch.setenv("TRIAGE_MODEL", "")
    monkeypatch.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")

    def no_network(*args, **kwargs):
        raise AssertionError("un test no debe usar la red (httpx)")

    monkeypatch.setattr(httpx, "get", no_network)
    ratelimit.get_gate.cache_clear()
    llm_cache.open_cache.cache_clear()
    limits.reset_balance_cache()
    yield
    ratelimit.get_gate.cache_clear()
    llm_cache.open_cache.cache_clear()
    limits.reset_balance_cache()
