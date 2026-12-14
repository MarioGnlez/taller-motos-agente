"""Comprobacion previa y sin LLM de si una peticion trata de motos del taller."""

import logging
import re
import unicodedata
from dataclasses import dataclass
from difflib import get_close_matches

from taller_agent.models import resolve_model
from taller_agent.schemas import Moto, Presupuesto, TipoPeticion

logger = logging.getLogger(__name__)

MENSAJE_RECHAZO = (
    "Solo atendemos consultas sobre motos del taller: revisiones, averias, piezas, precios "
    "y presupuestos. Esta peticion queda fuera de nuestro alcance."
)

# Una mencion directa a moto (o un modelo del taller) basta para dejar pasar la peticion.
_STRONG = {
    "moto", "motos", "motocicleta", "motocicletas", "scooter", "scooters", "escuter",
    "ciclomotor", "maxiscooter", "motero", "motera",
}  # fmt: skip
# Vocabulario del taller: por si solo no prueba nada, pero rescata las erratas con difflib.
_WEAK_WORDS = {
    "aceite", "filtro", "filtros", "cadena", "correa", "bateria", "arranque", "arranca",
    "ralenti", "ruido", "vibracion", "vibraciones", "escape", "manillar", "horquilla",
    "faro", "rueda", "ruedas", "llanta", "disco", "discos", "pinon", "variador", "valvulas",
    "itv", "cita", "taller", "precio", "precios", "cuesta", "cuestan", "km", "kms",
    "garantia", "stock", "pieza", "piezas", "recambio", "recambios", "mecanico",
    "diagnostico", "mantenimiento", "yamaha", "honda", "kawasaki", "ktm", "suzuki", "bmw",
    "ducati", "triumph", "vespa", "piaggio", "aprilia", "harley", "derbi", "kymco",
}  # fmt: skip
_WEAK_STEMS = (
    "freno", "frenad", "pastill", "chirri", "revis", "presupuest", "averi", "bujia",
    "neumati", "amortigu", "suspens", "embrague", "carbura", "cilindr", "kilomet",
    "manten", "transmis", "refriger", "pincha", "pinchaz",
)  # fmt: skip
# Solo coincidencia exacta o por raiz: una errata no debe convertir una palabra en ajena.
_OUT_WORDS = {
    "coche", "coches", "automovil", "turismo", "camion", "furgoneta", "autobus", "bici",
    "bicis", "bicicleta", "bicicletas", "patinete", "tractor", "barco", "avion",
    "autocaravana", "receta", "recetas", "cocina", "cocinar", "ingredientes", "paella",
    "tortilla", "postre", "oliva", "python", "javascript", "java", "html", "sql",
    "algoritmo", "programar", "programacion", "pelicula", "peliculas", "cancion", "poema",
    "chiste", "horoscopo", "futbol", "baloncesto", "pareja", "novia", "novio", "divorcio",
    "politico", "politicos", "elecciones", "gobierno", "presidente", "votar", "partido",
    "religion", "filosofia", "ordenador", "portatil", "iphone", "bitcoin", "hipoteca",
    "dieta", "adelgazar",
}  # fmt: skip
_OUT_PATTERNS = (
    re.compile(r"\bcapital de\b"),
    re.compile(r"\bquien (es|fue|era|gano|descubrio|escribio|invento)\b"),
    re.compile(r"\b(traduce|traduceme|resume|resumeme)\b"),
    re.compile(r"\b(escribe|escribeme|hazme|genera|crea)\b.{0,25}\b(codigo|programa|script|funcion)\b"),
    re.compile(r"\bconsejos? (de|para|sobre)\b.{0,15}\b(amor|ligar|relacion|vida)\b"),
)  # fmt: skip
_FUZZY_CUTOFF = 0.8
_FUZZY_VOCAB = sorted(w for w in _WEAK_WORDS | _STRONG if len(w) >= 6)
_FUZZY_STRONG = [w for w in _FUZZY_VOCAB if w in _STRONG]


@dataclass(frozen=True)
class Alcance:
    dentro: bool
    motivo: str


def _normalize(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in plain if unicodedata.category(c) != "Mn")


def _is_weak(token: str) -> bool:
    if token in _WEAK_WORDS or token.startswith(_WEAK_STEMS):
        return True
    return len(token) >= 6 and bool(get_close_matches(token, _FUZZY_VOCAB, 1, _FUZZY_CUTOFF))


def clasificar_peticion(texto: str) -> Alcance:
    """Rechaza solo lo claramente ajeno a las motos; ante la duda deja pasar la peticion."""
    plain = _normalize(texto)
    tokens = re.findall(r"[a-z0-9]+", plain)
    if resolve_model(texto) or any(
        t in _STRONG or (len(t) >= 6 and get_close_matches(t, _FUZZY_STRONG, 1, _FUZZY_CUTOFF))
        for t in tokens
    ):
        return Alcance(True, "menciona una moto o un modelo del taller")
    out = next((t for t in tokens if t in _OUT_WORDS), None)
    out = out or next((m.group(0) for p in _OUT_PATTERNS if (m := p.search(plain))), None)
    if out:
        logger.info("Peticion fuera de alcance por %r", out)
        return Alcance(False, f"tema ajeno al taller ({out!r}) y sin mencion a motos")
    if any(_is_weak(t) for t in tokens):
        return Alcance(True, "vocabulario de taller")
    return Alcance(True, "sin senales claras: se deja pasar al agente")


def presupuesto_fuera_de_alcance() -> Presupuesto:
    """Presupuesto vacio y coherente para una peticion rechazada sin llamar al LLM."""
    return Presupuesto(
        moto=Moto(marca="Sin indicar", modelo="Sin indicar"),
        tipo_peticion=TipoPeticion.FUERA_DE_ALCANCE,
        observaciones=[MENSAJE_RECHAZO],
        requiere_revision_presencial=True,
    )
