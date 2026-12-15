# Agente de presupuestos para un taller de motos

Proyecto de la opcion B (bucles alrededor de un agente). El alcance completo esta en [PLAN.md](PLAN.md); no se reescribe salvo que lo pida Mario.

Un cliente escribe en texto libre (modelo, km, sintoma o pieza). Un agente DeepAgents consulta el manual (RAG), el catalogo y los tiempos de mano de obra, calcula el total con codigo y deja un borrador de presupuesto. Un verificador comprueba el borrador con los criterios C1-C6 y devuelve correcciones (maximo 2 reintentos). Una persona aprueba, edita o rechaza cada borrador en la interfaz Gradio. Las trazas van a Langfuse y alimentan el bucle de mejora (v1 a v2).

## Ejecucion
Ver [docs/dev/como-ejecutar.md](docs/dev/como-ejecutar.md). Resumen: `uv sync`, `uv run pytest`, `uv run ruff check .`.

## Estructura
`src/taller_agent/` codigo, `data/` datos ilustrativos, `app/` interfaz, `evals/` bucle de mejora, `docs/` memoria y documentacion de desarrollo. Detalle en [docs/dev/arquitectura.md](docs/dev/arquitectura.md).

## Convenciones
- Python 3.12 con uv. Multiplataforma: `pathlib`, `encoding="utf-8"`, sin scripts .sh/.bat/.ps1.
- Codigo en ingles; textos de usuario y documentacion en castellano.
- Conventional Commits en castellano, sin emojis ni firmas de herramientas. Una rama y un PR por fase.
- No leer ni subir `.env`.
- Al terminar cada fase se actualizan este fichero y `docs/dev/`.

## Estado actual
Fases 0 a 5 con el codigo hecho y probado solo con modelos falsos y mocks (223 tests sin red; interfaz Gradio rediseñada como chat con triaje en codigo y dos vistas separadas: Cliente, con chat y presupuesto de solo lectura, y Taller, con cola de borradores y decision humana); nada se ha ejecutado con un LLM real (falta clave de OpenRouter con saldo y las de Langfuse en `.env`). Fase 6: dataset de 40 casos y scripts de evals hechos; v1 y v2 sin ejecutar, `docs/mejora/` no existe. Fases 7 y 8: borradores escritos (`docs/memoria.md`, `docs/diagramas/`, `docs/guion_video.md`, `README.md`, `CHANGELOG.md`); el punto 7 de la memoria y los enlaces del punto 9 estan marcados como pendientes y no llevan cifras. Optimizacion para claves gratuitas de OpenRouter (modelos `:free`, limites por numero de peticiones) hecha y probada solo con modelos falsos: contexto precalculado por codigo (`context.py`) para que el caso normal haga 1 llamada del agente, limitador por minuto y contador diario (`ratelimit.py`), gestion de 429, cache en disco (`llm_cache.py`), `JUDGE_MODE=auto` (C4 y C5 en codigo si el caso es claro) y `run_eval` con estimacion de peticiones; variables en `docs/dev/como-ejecutar.md`. Triaje del chat (`triage.py`, `TRIAGE_MODE=auto|siempre|reglas`): reglas en lo evidente, una llamada pequena al modelo en lo ambiguo (hasta 1 peticion extra por mensaje), validacion del `ayudar` en codigo y caida a reglas si falla; probado solo con falsos. Siguiente: con claves, ejecutar la v1 (`--dry-run` primero), analizar, crear la v2, comparar y rellenar la memoria. No inventar resultados. Ver [docs/dev/progreso.md](docs/dev/progreso.md).
