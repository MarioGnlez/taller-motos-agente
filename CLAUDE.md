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
Fases 0, 1 y 2 hechas (andamiaje, datos, RAG y herramientas). Fase 3 con el codigo hecho pero sin validar con LLM real (faltan las claves de OpenRouter y Langfuse en `.env`). Fase 4 con el codigo hecho (`verifier.py`, `run_verified`) y probada con juez y agente falsos; falta el caso con traza real. Peticiones de Mario hechas: filtro de alcance previo (`scope.py`) y herramientas deterministas nuevas (`tools.py`), sin probar con LLM real. Fase 5 (interfaz Gradio, `app/app.py`) con el codigo hecho y probada solo con mocks. Siguiente: fase 6 (conjunto de evals y analisis de trazas); lo que requiere LLM real espera una clave de OpenRouter con saldo. Ver [docs/dev/progreso.md](docs/dev/progreso.md).
