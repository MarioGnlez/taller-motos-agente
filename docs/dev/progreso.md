# Progreso

| Fase | Estado | Notas |
|---|---|---|
| 0 Andamiaje | hecho | Proyecto uv, CI en 3 sistemas, repositorio privado. Pendiente: claves en `.env` (Mario) |
| 1 Datos | hecho | 8 manuales, guia de sintomas, politicas, 78 piezas y 40 tiempos. Validador: `uv run python -m taller_agent.data_check` |
| 2 RAG y herramientas | hecho | `rag.py`, `tools.py`, `schemas.py`, `models.py`. 127 fragmentos indexados, 25 tests sin LLM |
| 3 Bucle del agente | bloqueado | Codigo y tests con modelo falso hechos (`agent.py`, `pipeline.py`, `tracing.py`, `prompts/v1.md`). Falta comprobar con LLM real y ver las trazas en Langfuse: necesita las claves en `.env` |
| 4 Verificacion | pendiente | |
| 5 Interfaz Gradio | pendiente | |
| 6 Bucle de mejora | pendiente | |
| 7 Memoria | pendiente | |
| 8 Pulido y entrega | pendiente | |

## Bloqueado por Mario
- Claves de OpenRouter y Langfuse en `.env`.
