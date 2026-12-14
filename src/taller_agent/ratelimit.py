"""Limites por numero de peticiones (claves gratuitas): ritmo por minuto, tope diario y 429."""

import asyncio
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path

import openai
from langchain_core.rate_limiters import BaseRateLimiter

from taller_agent.config import get_settings
from taller_agent.limits import BudgetExceeded

logger = logging.getLogger(__name__)

USAGE_FILE = "uso_diario.json"
MAX_RETRIES = 2
BACKOFF_BASE_S = 2.0
# Una espera mayor que esto no es un limite por minuto: se corta en vez de bloquear la peticion.
MAX_WAIT_S = 60.0
_DAILY_MARKERS = ("per-day", "per day", "perday", "daily", "al dia")


class DailyLimitReached(BudgetExceeded):
    """Se agoto el tope diario de peticiones (local o devuelto por el servidor con un 429)."""


def _utc_today() -> date:
    # OpenRouter reinicia el limite diario a las 00:00 UTC.
    return datetime.now(UTC).date()


class DailyCounter:
    """Peticiones reales del dia en un JSON. Un cambio de fecha lo pone a cero."""

    def __init__(self, path: Path, today: Callable[[], date] = _utc_today) -> None:
        self.path = path
        self._today = today
        self._lock = threading.Lock()

    def _read(self) -> int:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data["fecha"] == self._today().isoformat():
                return int(data["peticiones"])
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError, OSError):
            logger.warning("Contador diario ilegible (%s): se reinicia.", self.path.name)
        return 0

    def _write(self, count: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        payload = {"fecha": self._today().isoformat(), "peticiones": count}
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, self.path)

    def used(self) -> int:
        with self._lock:
            return self._read()

    def increment(self) -> int:
        with self._lock:
            count = self._read() + 1
            self._write(count)
            return count

    def raise_to(self, count: int) -> None:
        """Sube el contador (nunca lo baja): el servidor dice que el dia esta agotado."""
        with self._lock:
            if self._read() < count:
                self._write(count)


class RequestGate(BaseRateLimiter):
    """Cubo de fichas por minuto mas tope diario; se invoca solo antes de una llamada real.

    LangChain llama a `acquire` despues de consultar la cache, asi que los aciertos de cache
    no gastan ritmo ni cuota. Espera en vez de fallar; el tope diario lanza DailyLimitReached.
    """

    def __init__(
        self,
        per_minute: int,
        daily_cap: int,
        counter: DailyCounter,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.capacity = max(1, per_minute)
        self.daily_cap = daily_cap
        self.counter = counter
        self._rate = self.capacity / 60
        self._tokens = float(self.capacity)
        self._clock = clock
        self._sleep = sleep
        self._last = clock()
        self._lock = threading.Lock()

    def check_daily(self) -> None:
        used = self.counter.used()
        if used >= self.daily_cap:
            raise DailyLimitReached(
                f"Se alcanzo el tope diario de peticiones al modelo ({used} de {self.daily_cap}). "
                "Vuelve a intentarlo manana (se reinicia a las 00:00 UTC), sube DAILY_REQUEST_CAP "
                "si tu clave lo permite o anade credito en OpenRouter."
            )

    def _take(self) -> float:
        """Coge una ficha y devuelve 0, o devuelve los segundos que faltan para tenerla."""
        with self._lock:
            now = self._clock()
            self._tokens = min(self.capacity, self._tokens + (now - self._last) * self._rate)
            self._last = now
            if self._tokens >= 1:
                self._tokens -= 1
                return 0.0
            return (1 - self._tokens) / self._rate

    def acquire(self, *, blocking: bool = True) -> bool:
        self.check_daily()
        while (wait := self._take()) > 0:
            if not blocking:
                return False
            logger.info("Limite de ritmo: espero %.1f s antes de llamar al modelo.", wait)
            self._sleep(wait)
        used = self.counter.increment()
        logger.info("Peticion real al modelo %d de %d hoy.", used, self.daily_cap)
        return True

    async def aacquire(self, *, blocking: bool = True) -> bool:
        return await asyncio.to_thread(self.acquire, blocking=blocking)

    def mark_exhausted(self) -> None:
        self.counter.raise_to(self.daily_cap)


@cache
def get_gate() -> RequestGate:
    """Puerta unica del proceso: el agente y el juez comparten ritmo y cuota."""
    s = get_settings()
    counter = DailyCounter(s.cache_dir / USAGE_FILE)
    return RequestGate(s.requests_per_minute, s.daily_request_cap, counter)


def _retry_after(exc: openai.RateLimitError) -> float | None:
    headers = getattr(exc.response, "headers", None) or {}
    try:
        if (ms := headers.get("retry-after-ms")) is not None:
            return float(ms) / 1000
        if (seconds := headers.get("retry-after")) is not None:
            return float(seconds)
    except ValueError:
        pass
    return None


def is_daily_limit(exc: openai.RateLimitError) -> bool:
    """El 429 indica tope diario. Si no se reconoce, se trata como limite por minuto."""
    text = f"{exc} {json.dumps(exc.body, default=str) if exc.body else ''}".lower()
    return any(marker in text for marker in _DAILY_MARKERS)


def wait_for_429(exc: openai.RateLimitError, attempt: int) -> float | None:
    """Segundos a esperar antes de reintentar, o None si no merece la pena esperar."""
    if is_daily_limit(exc):
        raise DailyLimitReached(
            "El servidor indica que se agoto el limite diario de peticiones de la clave (429). "
            "No se reintenta: vuelve a probar manana (00:00 UTC) o anade credito."
        ) from exc
    wait = _retry_after(exc)
    if wait is None:
        wait = BACKOFF_BASE_S * 2**attempt
    return wait if wait <= MAX_WAIT_S else None


def call_with_429_retry[T](
    call: Callable[[], T],
    gate: RequestGate | None = None,
    sleep: Callable[[float], None] | None = None,
    max_retries: int = MAX_RETRIES,
) -> T:
    """Ejecuta `call`; ante un 429 por minuto espera (Retry-After o exponencial) y reintenta.

    Cada reintento vuelve a pasar por la puerta, asi que cuenta como peticion real. Un 429
    diario marca el contador como agotado y propaga DailyLimitReached sin reintentar.
    """
    for attempt in range(max_retries + 1):
        try:
            return call()
        except openai.RateLimitError as exc:
            try:
                wait = wait_for_429(exc, attempt)
            except DailyLimitReached:
                if gate:
                    gate.mark_exhausted()
                raise
            if wait is None or attempt >= max_retries:
                raise
            logger.warning("429 por ritmo: reintento %d en %.1f s.", attempt + 1, wait)
            (sleep or time.sleep)(wait)
            if gate:
                gate.acquire()
    raise AssertionError("inalcanzable")
