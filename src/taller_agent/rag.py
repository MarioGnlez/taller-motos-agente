"""Indexado y busqueda sobre el manual y las politicas. Uso: uv run python -m taller_agent.rag"""

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer

from taller_agent.config import CHROMA_DIR, DATA_DIR
from taller_agent.data_check import MODELS
from taller_agent.models import resolve_model

logger = logging.getLogger(__name__)

# Multilingue, unos 120 M de parametros y funciona bien en CPU.
EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
COLLECTION = "taller"
GENERAL = "general"

_HEADING = re.compile(r"^(#{1,3})\s+(.*\S)\s*$")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_RANGE = re.compile(r"Aplica (?:de (\d+) a (\d+)|desde (\d+)) km")
_KM = re.compile(r"(\d{1,3}(?:[. ]\d{3})+|\d+)\s*km", re.IGNORECASE)
_NO_LIMIT = 10**9


@dataclass(frozen=True)
class Chunk:
    text: str
    source: str
    model: str
    section: str


@dataclass(frozen=True)
class SearchResult:
    text: str
    source: str
    model: str
    section: str
    score: float


def split_markdown(text: str, source: str, model: str) -> list[Chunk]:
    """Divide por encabezados ## y ###; la seccion es la ruta de encabezados sin el titulo."""
    chunks: list[Chunk] = []
    path: list[str] = []
    body: list[str] = []

    def flush() -> None:
        content = "\n".join(body).strip()
        if content and path:
            chunks.append(Chunk(content, source, model, " > ".join(path)))
        body.clear()

    for line in _COMMENT.sub("", text).splitlines():
        match = _HEADING.match(line)
        if match and len(match.group(1)) > 1:
            flush()
            level = len(match.group(1)) - 1
            path[:] = path[: level - 1] + [match.group(2)]
        else:
            body.append(line)
    flush()
    return chunks


def load_chunks(data_dir: Path = DATA_DIR) -> list[Chunk]:
    chunks: list[Chunk] = []
    files = sorted((data_dir / "manual").glob("*.md")) + [data_dir / "politicas.md"]
    for path in files:
        model = MODELS.get(path.stem, GENERAL)
        text = path.read_text(encoding="utf-8")
        chunks.extend(split_markdown(text, path.name, model))
    return chunks


def _embedding_text(chunk: Chunk) -> str:
    # El modelo y la seccion en el texto ayudan a que la consulta "MT-07 18000 km" encaje.
    return f"{chunk.model} - {chunk.section}\n{chunk.text}"


@lru_cache(maxsize=1)
def _embedder() -> SentenceTransformer:
    return SentenceTransformer(EMBEDDING_MODEL)


def _embed(texts: list[str]) -> list[list[float]]:
    return _embedder().encode(texts, normalize_embeddings=True).tolist()


def _collection(persist_dir: Path) -> chromadb.Collection:
    client = chromadb.PersistentClient(path=str(persist_dir))
    return client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})


def _metadata(chunk: Chunk) -> dict[str, str | int]:
    meta: dict[str, str | int] = {
        "source": chunk.source,
        "model": chunk.model,
        "section": chunk.section,
    }
    match = _RANGE.search(chunk.text)
    if match:
        low, high, open_from = match.groups()
        meta["km_min"] = int(low or open_from)
        meta["km_max"] = int(high) if high else _NO_LIMIT
    return meta


def _query_km(query: str) -> int | None:
    match = _KM.search(query)
    return int(re.sub(r"[. ]", "", match.group(1))) if match else None


@lru_cache(maxsize=1)
def _manual_chunks() -> tuple[Chunk, ...]:
    return tuple(load_chunks())


def interval_chunk(model: str, km: int) -> Chunk | None:
    """Fragmento del manual del modelo cuyo intervalo de mantenimiento contiene `km`."""
    for chunk in _manual_chunks():
        if chunk.model != model or not chunk.section.startswith("Mantenimiento por kilometraje >"):
            continue
        meta = _metadata(chunk)
        if "km_min" in meta and meta["km_min"] <= km <= meta["km_max"]:
            return chunk
    return None


def general_data(model: str) -> str | None:
    """Texto de la seccion "Datos generales" del manual del modelo."""
    for chunk in _manual_chunks():
        if chunk.model == model and chunk.section.endswith("Datos generales"):
            return chunk.text
    return None


def build_index(data_dir: Path = DATA_DIR, persist_dir: Path = CHROMA_DIR) -> int:
    """Reconstruye el indice desde cero y devuelve el numero de fragmentos."""
    chunks = load_chunks(data_dir)
    client = chromadb.PersistentClient(path=str(persist_dir))
    try:
        client.delete_collection(COLLECTION)
    except Exception:  # noqa: BLE001 - chromadb lanza distintos tipos si no existe
        logger.debug("No habia coleccion previa")
    collection = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
    collection.add(
        ids=[f"{c.source}#{i}" for i, c in enumerate(chunks)],
        documents=[c.text for c in chunks],
        embeddings=_embed([_embedding_text(c) for c in chunks]),
        metadatas=[_metadata(c) for c in chunks],
    )
    logger.info("Indexados %d fragmentos en %s", len(chunks), persist_dir)
    return len(chunks)


def _query(
    collection: chromadb.Collection, embedding: list[float], where: dict | None, n: int
) -> list[SearchResult]:
    found = collection.query(query_embeddings=[embedding], n_results=n, where=where)
    return [
        SearchResult(text, str(m["source"]), str(m["model"]), str(m["section"]), 1 - distance)
        for text, m, distance in zip(
            found["documents"][0], found["metadatas"][0], found["distances"][0], strict=True
        )
    ]


def search(
    query: str, model: str | None = None, k: int = 4, persist_dir: Path = CHROMA_DIR
) -> list[SearchResult]:
    """Busca los k fragmentos mas cercanos, con model incluye tambien los generales.

    Sin model, se intenta deducir de la consulta. Si la consulta menciona un kilometraje,
    el intervalo de mantenimiento que lo contiene va primero: los embeddings no comparan
    cifras y "20000 km" no se acerca a "18000 km".
    """
    collection = _collection(persist_dir)
    model = model or resolve_model(query)
    scope = {"model": {"$in": [model, GENERAL]}} if model else None
    embedding = _embed([query])[0]

    results: list[SearchResult] = []
    km = _query_km(query)
    if km is not None:
        in_range = [{"km_min": {"$lte": km}}, {"km_max": {"$gte": km}}]
        where = {"$and": [*in_range, scope]} if scope else {"$and": in_range}
        results = _query(collection, embedding, where, min(k, 2))
    seen = {(r.source, r.section) for r in results}
    for result in _query(collection, embedding, scope, k):
        if len(results) < k and (result.source, result.section) not in seen:
            results.append(result)
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    build_index()
