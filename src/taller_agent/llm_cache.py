"""Cache de respuestas del LLM en SQLite (langchain_community no esta instalado)."""

import hashlib
import logging
import sqlite3
import threading
import warnings
from functools import cache
from pathlib import Path

from langchain_core.caches import RETURN_VAL_TYPE, BaseCache
from langchain_core.load import dumps, loads
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration

logger = logging.getLogger(__name__)

CACHE_FILE = "llm_cache.sqlite"
HIT_FLAG = "cache_hit"


def _truncada(gen) -> bool:
    info = getattr(gen, "generation_info", None) or {}
    return info.get("finish_reason") == "length"


class SQLiteCache(BaseCache):
    """Clave: modelo y parametros (llm_string) mas mensajes (prompt).

    Los aciertos salen marcados con `response_metadata[HIT_FLAG]` y sin tokens, para que
    RunGuard no los cuente como uso real.
    """

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute("CREATE TABLE IF NOT EXISTS llm (key TEXT PRIMARY KEY, value TEXT)")

    @staticmethod
    def _key(prompt: str, llm_string: str) -> str:
        return hashlib.sha256(f"{llm_string}\x00{prompt}".encode()).hexdigest()

    def lookup(self, prompt: str, llm_string: str) -> RETURN_VAL_TYPE | None:
        with self._lock:
            row = self._db.execute(
                "SELECT value FROM llm WHERE key = ?", (self._key(prompt, llm_string),)
            ).fetchone()
        if row is None:
            return None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # `loads` es beta y avisa en cada llamada
                generations = loads(row[0], allowed_objects="all")
        except Exception:  # una entrada corrupta equivale a un fallo de cache
            logger.warning("Entrada de la cache del LLM ilegible: se ignora.")
            return None
        for gen in generations:
            message = getattr(gen, "message", None)
            if isinstance(message, AIMessage):
                gen.message = message.model_copy(
                    update={
                        "usage_metadata": {
                            "input_tokens": 0,
                            "output_tokens": 0,
                            "total_tokens": 0,
                        },
                        "response_metadata": {**message.response_metadata, HIT_FLAG: True},
                    }
                )
        logger.info("Acierto de la cache del LLM: no se llama al modelo ni cuenta en el tope.")
        return generations

    def update(self, prompt: str, llm_string: str, return_val: RETURN_VAL_TYPE) -> None:
        stored = [g for g in return_val if isinstance(g, ChatGeneration)] or list(return_val)
        if any(_truncada(g) for g in stored):
            return  # una respuesta cortada por max_tokens no es reutilizable
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO llm (key, value) VALUES (?, ?)",
                (self._key(prompt, llm_string), dumps(stored)),
            )

    def clear(self, **kwargs) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM llm")


@cache
def open_cache(path: Path) -> SQLiteCache:
    """Una sola conexion por fichero para todos los modelos del proceso."""
    return SQLiteCache(path)
