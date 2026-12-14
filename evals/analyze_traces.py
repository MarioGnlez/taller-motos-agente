"""Informe de fallos de una version: `uv run evals/analyze_traces.py --version v1`."""

import argparse
import logging
import sys

import httpx
from langfuse.api.core.api_error import ApiError

from taller_agent import tracing
from taller_agent.evals import (
    IMPROVEMENT_DIR,
    aggregate_metrics,
    failure_patterns,
    fetch_remote,
    format_report,
    load_results,
    probable_causes,
    remote_summary,
    remote_to_results,
)

logger = logging.getLogger("analyze_traces")

LLM_MAX_TOKENS = 20_000
LLM_PROMPT = (
    "Resume en castellano, en un maximo de 8 lineas, las causas probables de estos fallos de un "
    "agente de presupuestos de motos y propone un cambio concreto por causa. Usa solo los datos "
    "dados."
)


def llm_summary(metrics: dict, causes: list[str]) -> str:
    """Resumen opcional con el modelo juez, con los topes de limits.py y comprobando saldo."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from taller_agent.agent import build_chat_model
    from taller_agent.config import get_settings
    from taller_agent.limits import Limits, RunGuard, check_key_balance

    check_key_balance()
    s = get_settings()
    model = build_chat_model(s.openrouter_judge_model or None, s.max_output_tokens)
    guard = RunGuard(Limits(1, 1, s.request_timeout_s, LLM_MAX_TOKENS))
    data = f"Metricas: {metrics}\nCausas: {causes}"
    answer = model.invoke(
        [SystemMessage(LLM_PROMPT), HumanMessage(data)], config={"callbacks": [guard]}
    )
    return str(answer.content)


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera docs/mejora/informe_<version>.md.")
    parser.add_argument("--version", required=True)
    parser.add_argument("--con-llm", action="store_true", help="Anade un resumen con el juez")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    results = load_results(args.version)
    traces: list[dict] = []
    client = tracing.get_langfuse()
    if client is None:
        logger.info("Langfuse no esta configurado: solo se usan los resultados locales.")
    else:
        try:
            traces = fetch_remote(client, args.version)
        except (ApiError, httpx.HTTPError) as exc:
            logger.warning("No se pudo leer Langfuse (%s): se usan los resultados locales.", exc)
    note = remote_summary(traces, results) if client and traces else None
    if not results and traces:
        results = remote_to_results(traces, args.version)
        logger.info("Sin resultados locales: informe reconstruido desde Langfuse.")
    report = format_report(args.version, results, note)
    if args.con_llm and results:
        causes = probable_causes(failure_patterns(results))
        report += (
            f"\n## Resumen del modelo juez\n\n{llm_summary(aggregate_metrics(results), causes)}\n"
        )
    path = IMPROVEMENT_DIR / f"informe_{args.version}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    print(f"Informe escrito en {path}")
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
