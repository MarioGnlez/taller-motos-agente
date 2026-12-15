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
Fases 0 a 8 con el codigo hecho (262 tests sin red). Interfaz Gradio en dos vistas separadas: Cliente (chat con triaje por reglas y una llamada pequena al modelo, presupuesto de solo lectura) y Taller (cola de borradores, edicion y decision humana). Optimizacion para claves gratuitas (contexto precalculado por codigo, limitador, cache, `JUDGE_MODE=auto`, topes de gasto). Las evaluaciones v1 y v2 se ejecutaron con un LLM real (`deepseek/deepseek-v4-flash-0731`) sobre los 40 casos: aprobado a la primera de 82,5 % a 95 %, una ejecucion por version (`docs/mejora/`, memoria apartado 7). La v3 (operaciones de averia y rechazo de trabajos que el taller no hace) no existe. Video en `docs/video/demo.webm`, capturas en `docs/img/`. Pendiente de Mario: hacer publicas las trazas de Langfuse (IDs en el apartado 9 de la memoria), hacer publico el repositorio y enviar la entrega. No inventar resultados. Ver [docs/dev/progreso.md](docs/dev/progreso.md) y [docs/dev/como-ejecutar.md](docs/dev/como-ejecutar.md) (incluye como continuar en otro equipo).
