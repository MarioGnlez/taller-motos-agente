from pathlib import Path

import pytest

from taller_agent.rag import GENERAL, build_index, load_chunks, search, split_markdown

SAMPLE = """<!-- aviso -->
# Titulo

## Uno
Texto uno.

### Sub A
Texto A.

### Sub B
Texto B.

## Dos
Texto dos.
"""


def test_split_keeps_section_path():
    chunks = split_markdown(SAMPLE, "x.md", "Yamaha MT-07")
    assert [(c.section, c.text) for c in chunks] == [
        ("Uno", "Texto uno."),
        ("Uno > Sub A", "Texto A."),
        ("Uno > Sub B", "Texto B."),
        ("Dos", "Texto dos."),
    ]
    assert {c.source for c in chunks} == {"x.md"}
    assert {c.model for c in chunks} == {"Yamaha MT-07"}


def test_load_chunks_assigns_models():
    chunks = load_chunks()
    models = {c.model for c in chunks if c.source == "yamaha-mt-07.md"}
    assert models == {"Yamaha MT-07"}
    assert {c.model for c in chunks if c.source == "politicas.md"} == {GENERAL}
    assert {c.model for c in chunks if c.source == "guia_sintomas.md"} == {GENERAL}
    assert any(c.section == "Mantenimiento por kilometraje > 18000 km" for c in chunks)


@pytest.fixture(scope="module")
def index_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("chroma")
    build_index(persist_dir=path)
    return path


def test_build_index_is_idempotent(index_dir: Path):
    first = build_index(persist_dir=index_dir)
    assert build_index(persist_dir=index_dir) == first


def test_search_finds_18000_km_section(index_dir: Path):
    results = search("revision 20000 km MT-07", k=4, persist_dir=index_dir)
    assert any(r.source == "yamaha-mt-07.md" and r.section.endswith("18000 km") for r in results)


def test_search_filters_by_model(index_dir: Path):
    results = search("revision de frenos", model="Honda CB500F", k=8, persist_dir=index_dir)
    assert results
    assert {r.model for r in results} <= {"Honda CB500F", GENERAL}
