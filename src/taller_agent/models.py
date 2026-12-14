"""Resolucion tolerante de nombres de modelo de moto."""

import re

from taller_agent.data_check import MODELS

CANONICAL = tuple(MODELS.values())

_ALIASES = {
    "Yamaha TMAX 560": ("tmax",),
    "Suzuki V-Strom 650": ("vstrom",),
    "Honda PCX 125": ("pcx",),
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _keys(name: str) -> set[str]:
    brand, _, short = name.partition(" ")
    return {_norm(name), _norm(short), *_ALIASES.get(name, ())}


def resolve_model(text: str) -> str | None:
    """Devuelve el nombre canonico si el texto menciona un unico modelo, o None."""
    squashed = _norm(text)
    if not squashed:
        return None
    found = {name for name in CANONICAL if any(key in squashed for key in _keys(name))}
    return found.pop() if len(found) == 1 else None
