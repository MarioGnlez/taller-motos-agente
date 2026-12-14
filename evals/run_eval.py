"""Ejecuta el conjunto de evaluacion con una version del agente: `uv run evals/run_eval.py -h`."""

import argparse
import logging
import sys
from pathlib import Path

from taller_agent.config import get_settings
from taller_agent.evals import (
    CONFIRM_ABOVE,
    DATASET_PATH,
    load_dataset,
    plan_batch,
    run_batch,
    select_cases,
)
from taller_agent.pipeline import run_verified
from taller_agent.ratelimit import get_gate

logger = logging.getLogger("run_eval")


def main() -> int:
    parser = argparse.ArgumentParser(description="Ejecuta el dataset de evaluacion.")
    parser.add_argument("--version", required=True, help="Version del agente, por ejemplo v1")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--limit", type=int, help="Solo los N primeros casos")
    parser.add_argument("--ids", help="Ids separados por comas, por ejemplo e01,e02")
    parser.add_argument("--max-usd", type=float, help="Tope de gasto del lote (EVAL_MAX_USD)")
    parser.add_argument("--dry-run", action="store_true", help="Lista los casos sin llamar a nada")
    parser.add_argument("--resume", action="store_true", help="Salta los casos con resultado")
    parser.add_argument(
        "--yes", action="store_true", help=f"Confirma lotes de mas de {CONFIRM_ABOVE}"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    settings = get_settings()
    max_usd = settings.eval_max_usd if args.max_usd is None else args.max_usd
    try:
        ids = args.ids.split(",") if args.ids else None
        casos = select_cases(load_dataset(args.dataset), ids, args.limit)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    plan = plan_batch(casos, args.version, max_usd, args.resume, settings)
    print(
        f"Version {args.version}: {len(plan.to_run)} casos a ejecutar "
        f"({len(plan.free)} se rechazan por alcance sin gasto, {len(plan.skipped)} omitidos por "
        f"--resume). Gasto maximo estimado: {plan.max_estimated_usd:.2f} USD "
        f"(tope del lote {plan.max_usd:.2f} USD)."
    )
    gate = get_gate()
    used = gate.counter.used()
    print(
        f"Peticiones estimadas al LLM: {plan.requests_estimated} "
        f"({plan.duplicates} repetidas servidas por la cache); tope diario {gate.daily_cap}, "
        f"usadas hoy {used}, quedan {max(0, gate.daily_cap - used)}."
    )
    if plan.requests_estimated > gate.daily_cap - used:
        print(
            "El lote no cabe en lo que queda hoy: se detendra al llegar al tope y se podra "
            "continuar con --resume.",
            file=sys.stderr,
        )
    if args.dry_run:
        for caso in plan.to_run:
            print(f"  {caso.id} [{caso.tipo}]{' (sin gasto)' if caso in plan.free else ''}")
        return 0
    if len(plan.to_run) > CONFIRM_ABOVE and not args.yes:
        print(
            f"Lote de mas de {CONFIRM_ABOVE} casos: repite el comando con --yes.", file=sys.stderr
        )
        return 2
    outcome = run_batch(plan, run_verified, settings.eval_price_per_mtok_usd)
    print(f"Ejecutados {outcome.ejecutados}, gasto estimado {outcome.gasto_usd:.4f} USD.")
    if outcome.detenido_por:
        print(f"Lote detenido: {outcome.detenido_por}", file=sys.stderr)
        print("Reanuda mas tarde con --resume: los casos hechos no se repiten.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
