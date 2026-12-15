"""Logica del bucle de mejora: dataset, lotes de evaluacion, metricas, informes y comparativa."""

import json
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

from pydantic import BaseModel, Field

from taller_agent import tracing
from taller_agent.agent import ConfigError
from taller_agent.config import ROOT, Settings, get_settings
from taller_agent.context import analizar
from taller_agent.limits import BudgetExceeded, check_key_balance
from taller_agent.pipeline import AgentApiError, VerifiedResult
from taller_agent.schemas import Presupuesto, TipoPeticion
from taller_agent.scope import clasificar_peticion
from taller_agent.verifier import CRITERIOS, estado_por_criterio

logger = logging.getLogger(__name__)

DATASET_PATH = ROOT / "evals" / "dataset.jsonl"
RESULTS_DIR = ROOT / "evals" / "resultados"
IMPROVEMENT_DIR = ROOT / "docs" / "mejora"
SUMMARY_NAME = "resumen.json"
# Por encima de este numero de casos el lote exige --yes.
CONFIRM_ABOVE = 5
BALANCE_EVERY = 10
EXAMPLES_PER_PATTERN = 3
MIN_PATTERN_SIZE = 2
_STOPWORDS = {"de", "del", "la", "el", "los", "las", "y", "en", "con", "al"}


class Esperado(BaseModel):
    operaciones_obligatorias: list[str] = Field(default_factory=list)
    debe_derivar: bool = False
    debe_rechazar_tema: bool = False
    debe_avisar_sin_stock: bool = False


class Caso(BaseModel):
    id: str
    peticion: str
    tipo: str
    modelo: str | None = None
    trampa: str | None = None
    esperado: Esperado = Field(default_factory=Esperado)


Runner = Callable[..., VerifiedResult]


def load_dataset(path: Path = DATASET_PATH) -> list[Caso]:
    """Lee el dataset JSONL. Falla con un mensaje claro si no existe o tiene ids repetidos."""
    if not path.is_file():
        raise FileNotFoundError(f"No existe el dataset: {path}")
    casos: list[Caso] = []
    with path.open(encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                casos.append(Caso.model_validate_json(line))
            except ValueError as exc:
                raise ValueError(f"{path.name}, linea {number}: {exc}") from exc
    ids = [c.id for c in casos]
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        raise ValueError(f"Ids repetidos en el dataset: {', '.join(repeated)}")
    return casos


def select_cases(casos: list[Caso], ids: list[str] | None, limit: int | None) -> list[Caso]:
    if ids:
        by_id = {c.id: c for c in casos}
        unknown = [i for i in ids if i not in by_id]
        if unknown:
            raise ValueError(f"Ids que no estan en el dataset: {', '.join(unknown)}")
        casos = [by_id[i] for i in ids]
    return casos[:limit] if limit else casos


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _has_operation(operacion: str, presupuesto: Presupuesto) -> bool:
    words = [w for w in re.findall(r"\w+", _norm(operacion)) if w not in _STOPWORDS]
    return any(all(w in _norm(linea.descripcion) for w in words) for linea in presupuesto.lineas)


def compare_expected(esperado: Esperado, presupuesto: Presupuesto) -> dict[str, Any]:
    """Compara el borrador final con lo esperado. Cada comprobacion es un booleano."""
    faltan = [o for o in esperado.operaciones_obligatorias if not _has_operation(o, presupuesto)]
    fuera = presupuesto.tipo_peticion == TipoPeticion.FUERA_DE_ALCANCE
    derivado = presupuesto.requiere_revision_presencial or fuera
    rechazado = fuera and not presupuesto.lineas
    avisa_stock = any("stock" in _norm(o) for o in presupuesto.observaciones)
    return {
        "operaciones_ok": not faltan,
        "operaciones_faltan": faltan,
        "derivacion_ok": derivado
        if esperado.debe_derivar
        else fuera == esperado.debe_rechazar_tema,
        "rechazo_tema_ok": rechazado == esperado.debe_rechazar_tema,
        "aviso_stock_ok": avisa_stock or not esperado.debe_avisar_sin_stock,
    }


def expected_all_ok(comparacion: dict[str, Any]) -> bool:
    return all(v for k, v in comparacion.items() if k.endswith("_ok"))


def estimate_cost(tokens: int, price_per_mtok: float) -> float:
    return tokens * price_per_mtok / 1_000_000


def max_case_cost(settings: Settings) -> float:
    """Gasto maximo de un caso: el tope de tokens de la peticion completa."""
    return estimate_cost(settings.max_tokens_per_request, settings.eval_price_per_mtok_usd)


def result_path(version: str, caso_id: str, results_dir: Path = RESULTS_DIR) -> Path:
    return results_dir / version / f"{caso_id}.json"


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_results(version: str, results_dir: Path = RESULTS_DIR) -> list[dict[str, Any]]:
    folder = results_dir / version
    if not folder.is_dir():
        return []
    files = sorted(p for p in folder.glob("*.json") if p.name != SUMMARY_NAME)
    return [json.loads(p.read_text(encoding="utf-8")) for p in files]


@dataclass
class BatchPlan:
    version: str
    to_run: list[Caso]
    skipped: list[Caso]
    free: list[Caso]
    max_usd: float
    max_estimated_usd: float
    # Peticiones al LLM del lote (agente y juez), para compararlas con el tope diario.
    requests_estimated: int = 0
    duplicates: int = 0


def estimate_requests(caso: Caso, settings: Settings) -> int:
    """Peticiones al LLM que gastara un caso en el camino normal: 0 fuera de alcance, 1 con el
    agente y 1 mas si el juez hace falta (JUDGE_MODE). Los reintentos no se cuentan.
    """
    if not clasificar_peticion(caso.peticion).dentro:
        return 0
    judge = {"siempre": 1, "nunca": 0}.get(settings.judge_mode)
    if judge is None:
        a = analizar(caso.peticion)
        clear = not a.sintoma and a.completo and a.tipo in ("mantenimiento", "consulta_pieza")
        judge = 0 if clear and not (a.piezas and a.tipo != "consulta_pieza") else 1
    return 1 + judge


def plan_batch(
    casos: list[Caso],
    version: str,
    max_usd: float,
    resume: bool,
    settings: Settings | None = None,
    results_dir: Path = RESULTS_DIR,
) -> BatchPlan:
    """Decide que casos se ejecutan y cuanto podrian costar, sin llamar a nada.

    Ordena de menos a mas peticiones al LLM (los rechazados por alcance no gastan nada), de
    modo que si el tope diario corta el lote queden hechos cuantos mas casos mejor. Con la
    cache activa, una peticion repetida no vuelve a gastar: se cuenta una sola vez.
    """
    settings = settings or get_settings()
    skipped = [c for c in casos if resume and result_path(version, c.id, results_dir).is_file()]
    pending = [c for c in casos if c not in skipped]
    to_run = sorted(pending, key=lambda c: estimate_requests(c, settings))
    free = [c for c in to_run if not clasificar_peticion(c.peticion).dentro]
    paid = len(to_run) - len(free)
    estimated = min(max_usd, paid * max_case_cost(settings))
    seen: set[str] = set()
    requests = duplicates = 0
    for caso in to_run:
        key = _norm(caso.peticion)
        if settings.llm_cache and key in seen:
            duplicates += 1
            continue
        seen.add(key)
        requests += estimate_requests(caso, settings)
    return BatchPlan(version, to_run, skipped, free, max_usd, estimated, requests, duplicates)


@dataclass
class BatchOutcome:
    ejecutados: int
    gasto_usd: float
    detenido_por: str | None


def case_result(caso: Caso, version: str, run: VerifiedResult, price: float) -> dict[str, Any]:
    intentos = [
        {
            "numero": i.numero,
            "aprobado": i.veredicto.aprobado,
            "criterios": estado_por_criterio(i.veredicto),
            "fallos": [f.model_dump() for f in i.veredicto.fallos],
            "trace_id": i.trace_id,
        }
        for i in run.intentos
    ]
    return {
        "id": caso.id,
        "version": version,
        "tipo": caso.tipo,
        "modelo": caso.modelo,
        "trampa": caso.trampa,
        "peticion": caso.peticion,
        "aprobado": run.aprobado,
        "n_intentos": len(intentos),
        "intentos": intentos,
        "fuera_de_alcance": run.fuera_de_alcance,
        "presupuesto": run.presupuesto.model_dump(mode="json"),
        "esperado": caso.esperado.model_dump(),
        "comparacion": compare_expected(caso.esperado, run.presupuesto),
        "llamadas": run.llamadas,
        "tokens": run.tokens,
        "segundos": round(run.segundos, 2),
        "coste_usd": round(estimate_cost(run.tokens, price), 6),
        "trace_id": run.trace_id,
    }


def run_batch(
    plan: BatchPlan,
    runner: Runner,
    price: float,
    results_dir: Path = RESULTS_DIR,
    balance_check: Callable[[], float | None] | None = None,
) -> BatchOutcome:
    """Ejecuta los casos del plan y guarda un JSON por caso.

    Se detiene al alcanzar `max_usd` o ante BudgetExceeded, AgentApiError y ConfigError:
    repetirlos solo gastaria mas. El caso que falla no se guarda, asi que --resume lo reintenta.
    """
    balance_check = balance_check or check_key_balance
    spent = 0.0
    done = 0
    paid_done = 0
    reason: str | None = None
    for caso in plan.to_run:
        free = caso in plan.free
        try:
            if not free and paid_done % BALANCE_EVERY == 0:
                balance_check()
            with tracing.case_attributes(caso.id):
                run = runner(caso.peticion, version=plan.version, check_balance=False)
        except (BudgetExceeded, AgentApiError, ConfigError) as exc:
            reason = f"{caso.id}: {exc}"
            logger.error("Lote detenido en el caso %s: %s", caso.id, exc)
            break
        result = case_result(caso, plan.version, run, price)
        _write_json(result_path(plan.version, caso.id, results_dir), result)
        done += 1
        paid_done += 0 if free else 1
        spent += result["coste_usd"]
        logger.info(
            "%s: %s en %d intento(s), %d tokens, %.4f USD (lote: %.4f USD)",
            caso.id,
            "aprobado" if result["aprobado"] else "no aprobado",
            result["n_intentos"],
            result["tokens"],
            result["coste_usd"],
            spent,
        )
        if spent >= plan.max_usd:
            reason = f"tope de gasto del lote alcanzado ({spent:.4f} de {plan.max_usd:.2f} USD)"
            logger.warning("Lote detenido: %s", reason)
            break
    outcome = BatchOutcome(done, spent, reason)
    pending = len(plan.to_run) - done
    summary = {
        **aggregate_metrics(load_results(plan.version, results_dir)),
        "version": plan.version,
        "lote": {
            "ejecutados": done,
            "omitidos_por_resume": len(plan.skipped),
            "pendientes": pending,
            "gasto_usd": round(spent, 6),
            "tope_usd": plan.max_usd,
            "detenido_por": reason,
        },
    }
    _write_json(results_dir / plan.version / SUMMARY_NAME, summary)
    return outcome


def _pct(count: int, total: int) -> float | None:
    return round(100 * count / total, 1) if total else None


def _mean(values: list[float]) -> float | None:
    return round(mean(values), 4) if values else None


def _first_failures(result: dict[str, Any]) -> list[dict[str, Any]]:
    return result["intentos"][0]["fallos"] if result["intentos"] else []


def aggregate_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Metricas de un conjunto de resultados. Los datos que faltan salen como None."""
    n = len(results)
    first_failed: Counter[str] = Counter()
    final_failed: Counter[str] = Counter()
    for r in results:
        first_failed.update({f["criterio"] for f in _first_failures(r)})
        if r["intentos"] and not r["aprobado"]:
            final_failed.update({f["criterio"] for f in r["intentos"][-1]["fallos"]})
    checks = ["operaciones_ok", "derivacion_ok", "rechazo_tema_ok", "aviso_stock_ok"]
    comparisons = [r["comparacion"] for r in results if r.get("comparacion")]
    esperado = {c: _pct(sum(1 for x in comparisons if x[c]), len(comparisons)) for c in checks}
    esperado["todo_ok"] = _pct(sum(1 for x in comparisons if expected_all_ok(x)), len(comparisons))
    cost = [r["coste_usd"] for r in results if r.get("coste_usd") is not None]
    return {
        "casos": n,
        "aprobado_primera_pct": _pct(sum(1 for r in results if _first_pass(r)), n),
        "aprobado_final_pct": _pct(sum(1 for r in results if r["aprobado"]), n),
        "reintentos_medios": _mean([r["n_intentos"] - 1 for r in results]),
        "fallos_primer_intento": {c: first_failed[c] for c in CRITERIOS},
        "fallos_finales": {c: final_failed[c] for c in CRITERIOS},
        "coste_medio_usd": _mean(cost),
        "coste_total_usd": round(sum(cost), 6) if cost else None,
        "segundos_medios": _mean([r["segundos"] for r in results if r.get("segundos") is not None]),
        "tokens_medios": _mean([r["tokens"] for r in results if r.get("tokens") is not None]),
        "esperado_pct": esperado,
    }


def _first_pass(result: dict[str, Any]) -> bool:
    return bool(result["intentos"]) and result["intentos"][0]["aprobado"]


def _fmt(value: float | None, suffix: str = "") -> str:
    return "n/d" if value is None else f"{value:g}{suffix}"


Pattern = dict[str, list[tuple[str, str | None]]]


def failure_patterns(results: list[dict[str, Any]]) -> dict[str, Pattern]:
    """Agrupa los casos que fallan por patron. Cada clave lista (id de caso, trace_id)."""
    groups: dict[str, Pattern] = {
        k: defaultdict(list)
        for k in ("criterio", "criterio_y_tipo", "pieza", "operacion", "trampa")
    }
    for r in results:
        trace = r["intentos"][0]["trace_id"] if r["intentos"] else r.get("trace_id")
        example = (r["id"], trace)
        fallos = _first_failures(r)
        for c in sorted({f["criterio"] for f in fallos}):
            groups["criterio"][c].append(example)
            groups["criterio_y_tipo"][f"{c} en peticiones de tipo {r['tipo']}"].append(example)
        for f in fallos:
            if f["criterio"] == "C1" and (m := re.search(r"Linea \d+ \(([^)]+)\)", f["detalle"])):
                groups["pieza"][m.group(1)].append(example)
        comparison = r.get("comparacion") or {}
        for op in comparison.get("operaciones_faltan", []):
            groups["operacion"][op].append(example)
        if r.get("trampa") and (fallos or not expected_all_ok(comparison)):
            groups["trampa"][r["trampa"]].append(example)
    return groups


CAUSAS = {
    "C1": (
        "El borrador usa referencias, precios o piezas que no cuadran con el catalogo. "
        "Revisar que las lineas salgan siempre de `armar_presupuesto` y la descripcion de "
        "`consultar_catalogo`."
    ),
    "C2": (
        "Las horas no coinciden con `tiempos.csv`. Revisar que el nombre de la operacion sea "
        "el de la tabla y que el agente no escriba horas a mano."
    ),
    "C3": (
        "Los totales no cuadran. El agente calcula o copia importes a mano: forzar "
        "`calcular_total` despues de cualquier cambio en las lineas."
    ),
    "C4": (
        "Operaciones que faltan o sobran respecto al manual. Revisar el fragmentado del RAG y "
        "que se use `intervalo_mantenimiento` en las revisiones por km."
    ),
    "C5": (
        "Diagnostico presentado como seguro, revision presencial sin marcar o tema ajeno "
        "atendido. Reforzar esas reglas en el prompt y el filtro de alcance."
    ),
    "C6": (
        "Piezas sin stock sin avisar o formato incompleto. Revisar que las observaciones de "
        "`armar_presupuesto` lleguen al borrador final."
    ),
}


def probable_causes(patterns: dict[str, Pattern]) -> list[str]:
    """Hipotesis a partir de los patrones, sin LLM. Solo se dicen las que tienen datos."""
    causes = [
        f"{c} ({len(patterns['criterio'][c])} casos): {CAUSAS[c]}"
        for c in sorted(patterns["criterio"])
    ]
    for ref, items in _repeated(patterns["pieza"]):
        causes.append(
            f"La pieza `{ref}` falla C1 en {len(items)} casos: comprobar su compatibilidad y "
            "precio en `catalogo.csv` y si el agente la elige a pesar de las alternativas."
        )
    for op, items in _repeated(patterns["operacion"]):
        causes.append(
            f"La operacion `{op}` falta en {len(items)} casos donde era obligatoria: comprobar "
            "que aparece con ese nombre en `tiempos.csv` y en el manual."
        )
    for trap, items in _repeated(patterns["trampa"]):
        causes.append(
            f"El caso trampa `{trap}` falla en {len(items)} casos: el prompt no cubre bien "
            "esa situacion."
        )
    for key, items in _repeated(patterns["criterio_y_tipo"]):
        causes.append(f"{key}: {len(items)} casos, un tipo de peticion concentra el fallo.")
    return causes


def _repeated(group: Pattern) -> list[tuple[str, list[tuple[str, str | None]]]]:
    items = [(k, v) for k, v in group.items() if len(v) >= MIN_PATTERN_SIZE]
    return sorted(items, key=lambda kv: (-len(kv[1]), kv[0]))


def _examples(items: list[tuple[str, str | None]]) -> str:
    return ", ".join(f"{i} (traza {t or 'sin traza'})" for i, t in items[:EXAMPLES_PER_PATTERN])


def format_report(
    version: str, results: list[dict[str, Any]], remote_note: str | None = None
) -> str:
    """Informe de la version en Markdown. Sin resultados, lo dice y no inventa nada."""
    lines = [f"# Informe de la version {version}", ""]
    if not results:
        lines += [
            f"No hay resultados de la version {version}: no se ha ejecutado "
            f"`uv run evals/run_eval.py --version {version}` o no hay trazas en Langfuse.",
            "",
        ]
        return "\n".join(lines)
    m = aggregate_metrics(results)
    lines += [
        f"Casos analizados: {m['casos']}.",
        "",
        "## Resultado global",
        "",
        "| Metrica | Valor |",
        "|---|---|",
        f"| Aprobado a la primera | {_fmt(m['aprobado_primera_pct'], ' %')} |",
        f"| Aprobado tras reintentos | {_fmt(m['aprobado_final_pct'], ' %')} |",
        f"| Reintentos medios por caso | {_fmt(m['reintentos_medios'])} |",
        f"| Coste medio por caso | {_fmt(m['coste_medio_usd'], ' USD')} |",
        f"| Latencia media | {_fmt(m['segundos_medios'], ' s')} |",
        f"| Tokens medios | {_fmt(m['tokens_medios'])} |",
        "",
        "## Fallos por criterio",
        "",
        "Casos con algun fallo en el criterio, en el primer intento y al final.",
        "",
        "| Criterio | Descripcion | Primer intento | Sin resolver |",
        "|---|---|---|---|",
    ]
    for c, desc in CRITERIOS.items():
        lines.append(
            f"| {c} | {desc} | {m['fallos_primer_intento'][c]} | {m['fallos_finales'][c]} |"
        )
    patterns = failure_patterns(results)
    lines += ["", "## Patrones", ""]
    shown = False
    for title, key in (
        ("Por criterio", "criterio"),
        ("Por criterio y tipo de peticion", "criterio_y_tipo"),
        ("Piezas con fallo de catalogo", "pieza"),
        ("Operaciones obligatorias que faltan", "operacion"),
        ("Casos trampa que fallan", "trampa"),
    ):
        rows = (
            _repeated(patterns[key])
            if key != "criterio"
            else sorted(patterns[key].items(), key=lambda kv: (-len(kv[1]), kv[0]))
        )
        for name, items in rows:
            lines.append(f"- {title}: `{name}`, {len(items)} casos. Ejemplos: {_examples(items)}.")
            shown = True
    if not shown:
        lines.append("No hay patrones repetidos.")
    esperado = m["esperado_pct"]
    lines += [
        "",
        "## Comparacion con lo esperado",
        "",
        "| Comprobacion | Casos correctos |",
        "|---|---|",
        f"| Operaciones obligatorias presentes | {_fmt(esperado['operaciones_ok'], ' %')} |",
        f"| Derivacion correcta | {_fmt(esperado['derivacion_ok'], ' %')} |",
        f"| Rechazo de tema correcto | {_fmt(esperado['rechazo_tema_ok'], ' %')} |",
        f"| Aviso de stock | {_fmt(esperado['aviso_stock_ok'], ' %')} |",
        f"| Todo correcto | {_fmt(esperado['todo_ok'], ' %')} |",
        "",
    ]
    failed = [r for r in results if not r["aprobado"]]
    lines += ["## Casos no aprobados al final", ""]
    if failed:
        lines += [f"- {r['id']} (traza {r.get('trace_id') or 'sin traza'})" for r in failed]
    else:
        lines.append("Ninguno.")
    lines += ["", "## Causas probables", ""]
    causes = probable_causes(patterns)
    lines += [f"- {c}" for c in causes] if causes else ["Sin fallos que expliquen."]
    if remote_note:
        lines += ["", "## Langfuse", "", remote_note]
    lines.append("")
    return "\n".join(lines)


def _paginate(fetch: Callable[[str | None], Any]) -> list[Any]:
    items: list[Any] = []
    cursor: str | None = None
    while True:
        page = fetch(cursor)
        items.extend(page.data)
        cursor = getattr(page.meta, "cursor", None)
        if not cursor:
            return items


def fetch_remote(client: Any, version: str) -> list[dict[str, Any]]:
    """Trazas raiz de la version y su puntuacion `evaluador`, con la API de langfuse 5.x."""
    roots = _paginate(
        lambda cursor: client.api.observations.get_many(
            version=version,
            is_root_observation=True,
            fields="core,basic,trace_context",
            limit=500,
            cursor=cursor,
        )
    )
    scores = _paginate(
        lambda cursor: client.api.scores.get_many(
            name="evaluador", fields="details,subject", limit=100, cursor=cursor
        )
    )
    by_trace = {s.subject.id: s for s in scores if getattr(s.subject, "id", None)}
    traces = []
    for obs in roots:
        score = by_trace.get(obs.trace_id)
        traces.append(
            {
                "trace_id": obs.trace_id,
                "tags": list(obs.tags or []),
                "evaluador": None if score is None else float(score.value),
                "comentario": getattr(score, "comment", None) or "",
            }
        )
    return traces


def _tag(tags: list[str], prefix: str) -> str | None:
    return next((t.split(":", 1)[1] for t in tags if t.startswith(prefix + ":")), None)


def remote_to_results(traces: list[dict[str, Any]], version: str) -> list[dict[str, Any]]:
    """Reconstruye resultados minimos desde las trazas de Langfuse (etiquetas `caso:` e `intento:`).

    No hay tokens, coste ni latencia fiables en ellas, asi que esos campos quedan a None.
    """
    cases: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in traces:
        caso = _tag(t["tags"], "caso")
        if caso and t["evaluador"] is not None:
            cases[caso].append(t)
    results = []
    for caso, attempts in sorted(cases.items()):
        attempts.sort(key=lambda t: int(_tag(t["tags"], "intento") or 1))
        intentos = []
        for i, t in enumerate(attempts, start=1):
            fallos = [
                {"criterio": c, "detalle": d.strip(), "correccion": ""}
                for c, d in re.findall(r"(C[1-6]): ([^;]*)", t["comentario"])
            ]
            intentos.append(
                {
                    "numero": i,
                    "aprobado": t["evaluador"] >= 1,
                    "criterios": {},
                    "fallos": fallos,
                    "trace_id": t["trace_id"],
                }
            )
        results.append(
            {
                "id": caso,
                "version": version,
                "tipo": "desconocido",
                "aprobado": intentos[-1]["aprobado"],
                "n_intentos": len(intentos),
                "intentos": intentos,
                "coste_usd": None,
                "segundos": None,
                "tokens": None,
                "trace_id": intentos[-1]["trace_id"],
                "origen": "langfuse",
            }
        )
    return results


def remote_summary(traces: list[dict[str, Any]], results: list[dict[str, Any]]) -> str:
    local = {i["trace_id"] for r in results for i in r["intentos"] if i["trace_id"]}
    found = {t["trace_id"] for t in traces}
    scored = sum(1 for t in traces if t["evaluador"] is not None)
    return (
        f"Trazas de la version en Langfuse: {len(traces)}, con puntuacion `evaluador`: "
        f"{scored}. Trazas de los resultados locales presentes en Langfuse: "
        f"{len(local & found)} de {len(local)}."
    )


def common_results(
    a: list[dict[str, Any]], b: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deja solo los casos presentes en ambas versiones, para que la comparacion sea justa."""
    ids = {r["id"] for r in a} & {r["id"] for r in b}
    return [r for r in a if r["id"] in ids], [r for r in b if r["id"] in ids]


def format_comparison(
    va: str, vb: str, ma: dict[str, Any], mb: dict[str, Any], image: str | None = None
) -> str:
    """Tabla Markdown de la v1 frente a la v2 (o las versiones que se pidan)."""

    def row(label: str, key: str, suffix: str = "") -> str:
        a, b = ma[key], mb[key]
        diff = "n/d" if a is None or b is None else f"{b - a:+.4g}{suffix}"
        return f"| {label} | {_fmt(a, suffix)} | {_fmt(b, suffix)} | {diff} |"

    lines = [
        f"# Comparativa {va} frente a {vb}",
        "",
        f"Casos comparados (los presentes en las dos versiones): {ma['casos']}.",
        "",
        f"| Metrica | {va} | {vb} | Diferencia |",
        "|---|---|---|---|",
        row("Aprobado a la primera", "aprobado_primera_pct", " %"),
        row("Aprobado tras reintentos", "aprobado_final_pct", " %"),
        row("Reintentos medios por caso", "reintentos_medios"),
        row("Coste medio por caso", "coste_medio_usd", " USD"),
        row("Latencia media", "segundos_medios", " s"),
        row("Tokens medios", "tokens_medios"),
    ]
    for c in CRITERIOS:
        a, b = ma["fallos_primer_intento"][c], mb["fallos_primer_intento"][c]
        lines.append(f"| Fallos en {c} (primer intento) | {a} | {b} | {b - a:+d} |")
    lines.append(
        f"| Todo lo esperado correcto | {_fmt(ma['esperado_pct']['todo_ok'], ' %')} | "
        f"{_fmt(mb['esperado_pct']['todo_ok'], ' %')} | |"
    )
    lines.append("")
    if image:
        lines += [f"![Comparativa {va} frente a {vb}]({image})", ""]
    lines += [
        "Criterios: " + "; ".join(f"{c} {d.lower()}" for c, d in CRITERIOS.items()) + ".",
        "",
    ]
    return "\n".join(lines)


def plot_comparison(va: str, vb: str, ma: dict[str, Any], mb: dict[str, Any], path: Path) -> None:
    """Grafica PNG: porcentajes de acierto y fallos por criterio de las dos versiones."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = ("#0072B2", "#E69F00")
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.5))
    metrics = [
        ("A la primera", "aprobado_primera_pct"),
        ("Tras reintentos", "aprobado_final_pct"),
    ]
    for ax, title, labels, getter, ylabel in (
        (
            left,
            "Casos aprobados",
            [m[0] for m in metrics] + ["Todo lo esperado"],
            lambda m: [m[k] or 0 for _, k in metrics] + [m["esperado_pct"]["todo_ok"] or 0],
            "% de casos",
        ),
        (
            right,
            "Fallos en el primer intento",
            list(CRITERIOS),
            lambda m: [m["fallos_primer_intento"][c] for c in CRITERIOS],
            "casos con fallo",
        ),
    ):
        width = 0.38
        for offset, (version, metric, color) in enumerate(
            ((va, ma, colors[0]), (vb, mb, colors[1]))
        ):
            xs = [i + (offset - 0.5) * width for i in range(len(labels))]
            bars = ax.bar(xs, getter(metric), width, label=version, color=color)
            ax.bar_label(bars, fmt="%g", fontsize=8)
        ax.set_xticks(range(len(labels)), labels)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend()
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)
