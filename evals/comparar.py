"""Comparativa entre dos versiones: `uv run evals/comparar.py v1 v2`."""

import argparse
import sys

from taller_agent.evals import (
    IMPROVEMENT_DIR,
    aggregate_metrics,
    common_results,
    format_comparison,
    load_results,
    plot_comparison,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera docs/mejora/comparativa.md.")
    parser.add_argument("antes")
    parser.add_argument("despues")
    args = parser.parse_args()

    a, b = load_results(args.antes), load_results(args.despues)
    for version, results in ((args.antes, a), (args.despues, b)):
        if not results:
            print(
                f"Error: no hay resultados de {version}; ejecuta "
                f"`uv run evals/run_eval.py --version {version}`.",
                file=sys.stderr,
            )
            return 1
    a, b = common_results(a, b)
    if not a:
        print("Error: las dos versiones no tienen ningun caso en comun.", file=sys.stderr)
        return 1
    ma, mb = aggregate_metrics(a), aggregate_metrics(b)
    image = f"comparativa_{args.antes}_{args.despues}.png"
    plot_comparison(args.antes, args.despues, ma, mb, IMPROVEMENT_DIR / image)
    path = IMPROVEMENT_DIR / "comparativa.md"
    path.write_text(format_comparison(args.antes, args.despues, ma, mb, image), encoding="utf-8")
    print(f"Comparativa escrita en {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
