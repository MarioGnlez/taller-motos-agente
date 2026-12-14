"""Validacion de los ficheros de data/. Uso: uv run python -m taller_agent.data_check"""

import csv
import re
import sys
from pathlib import Path

from taller_agent.config import ROOT

DATA = ROOT / "data"

MODELS = {
    "yamaha-mt-07": "Yamaha MT-07",
    "yamaha-tmax-560": "Yamaha TMAX 560",
    "honda-cb500f": "Honda CB500F",
    "honda-pcx-125": "Honda PCX 125",
    "kawasaki-z650": "Kawasaki Z650",
    "ktm-390-duke": "KTM 390 Duke",
    "bmw-r-1250-gs": "BMW R 1250 GS",
    "suzuki-v-strom-650": "Suzuki V-Strom 650",
}
CATEGORIES = {
    "aceite",
    "filtros",
    "frenos",
    "transmision",
    "encendido",
    "neumaticos",
    "electrico",
    "refrigeracion",
    "consumibles",
}
CATALOG_COLUMNS = [
    "ref",
    "descripcion",
    "categoria",
    "modelos_compatibles",
    "precio_sin_iva",
    "stock",
]
TIMES_COLUMNS = ["operacion", "modelo", "horas"]
EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf]")


def _read_csv(path: Path, columns: list[str], errors: list[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != columns:
            errors.append(f"{path.name}: cabecera {reader.fieldnames}, se esperaba {columns}")
            return []
        rows = list(reader)
    for number, row in enumerate(rows, start=2):
        if None in row or None in row.values():
            errors.append(f"{path.name}:{number}: numero de columnas incorrecto")
    return rows


def check_catalog(errors: list[str]) -> list[dict[str, str]]:
    rows = _read_csv(DATA / "catalogo.csv", CATALOG_COLUMNS, errors)
    valid_models = set(MODELS.values())
    seen: set[str] = set()
    per_model = dict.fromkeys(valid_models, 0)
    for row in rows:
        ref = row["ref"]
        if ref in seen:
            errors.append(f"catalogo.csv: referencia repetida {ref}")
        seen.add(ref)
        if row["categoria"] not in CATEGORIES:
            errors.append(f"catalogo.csv: {ref} categoria desconocida {row['categoria']!r}")
        compatible = row["modelos_compatibles"].split("|")
        if compatible != ["todos"]:
            for name in compatible:
                if name not in valid_models:
                    errors.append(f"catalogo.csv: {ref} modelo desconocido {name!r}")
                else:
                    per_model[name] += 1
        else:
            for name in per_model:
                per_model[name] += 1
        try:
            if float(row["precio_sin_iva"]) <= 0:
                errors.append(f"catalogo.csv: {ref} precio no positivo")
        except ValueError:
            errors.append(f"catalogo.csv: {ref} precio no numerico")
        if not row["stock"].isdigit():
            errors.append(f"catalogo.csv: {ref} stock no entero")
    if sum(1 for row in rows if row["stock"] == "0") < 6:
        errors.append("catalogo.csv: debe haber al menos 6 piezas sin stock")
    for name, count in per_model.items():
        if count == 0:
            errors.append(f"catalogo.csv: {name} no tiene piezas")
    return rows


def check_times(errors: list[str]) -> list[dict[str, str]]:
    rows = _read_csv(DATA / "tiempos.csv", TIMES_COLUMNS, errors)
    valid = set(MODELS.values()) | {"generico"}
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row["operacion"], row["modelo"])
        if key in seen:
            errors.append(f"tiempos.csv: fila repetida {key}")
        seen.add(key)
        if row["modelo"] not in valid:
            errors.append(f"tiempos.csv: modelo desconocido {row['modelo']!r}")
        try:
            if float(row["horas"]) <= 0:
                errors.append(f"tiempos.csv: {key} horas no positivas")
        except ValueError:
            errors.append(f"tiempos.csv: {key} horas no numericas")
    return rows


def check_manual(errors: list[str]) -> None:
    manual = DATA / "manual"
    for stem, name in MODELS.items():
        path = manual / f"{stem}.md"
        if not path.is_file():
            errors.append(f"manual: falta {path.name}")
            continue
        text = path.read_text(encoding="utf-8")
        if f"# {name}" not in text:
            errors.append(f"{path.name}: el titulo no menciona {name!r}")
        for section in ("## Mantenimiento por kilometraje", "## Sintomas frecuentes"):
            if section not in text:
                errors.append(f"{path.name}: falta la seccion {section!r}")
        if "ilustrativ" not in text.lower():
            errors.append(f"{path.name}: falta el aviso de datos ilustrativos")
    for extra in ("guia_sintomas.md",):
        if not (manual / extra).is_file():
            errors.append(f"manual: falta {extra}")


def check_policies(errors: list[str]) -> None:
    path = DATA / "politicas.md"
    if not path.is_file():
        errors.append("falta politicas.md")
        return
    text = path.read_text(encoding="utf-8")
    for needle in ("21", "garant", "pendiente", "pintura", "chapa"):
        if needle not in text.lower():
            errors.append(f"politicas.md: no menciona {needle!r}")


def check_no_emoji(errors: list[str]) -> None:
    for path in DATA.rglob("*"):
        if path.suffix in {".md", ".csv"} and EMOJI.search(path.read_text(encoding="utf-8")):
            errors.append(f"{path.relative_to(DATA)}: contiene emojis")


def run_checks() -> list[str]:
    errors: list[str] = []
    check_catalog(errors)
    times = check_times(errors)
    check_manual(errors)
    check_policies(errors)
    check_no_emoji(errors)
    operations = {row["operacion"] for row in times}
    for stem in MODELS:
        path = DATA / "manual" / f"{stem}.md"
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8").lower()
        if not any(op in text for op in operations):
            errors.append(f"{path.name}: no cita ninguna operacion de tiempos.csv")
    for forbidden in ("pintura", "chapa", "tuning"):
        if any(forbidden in op for op in operations):
            errors.append(
                f"tiempos.csv: contiene una operacion que el taller no hace ({forbidden})"
            )
    return errors


def main() -> int:
    errors = run_checks()
    for error in errors:
        print(error)
    if not errors:
        print("Datos correctos")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
