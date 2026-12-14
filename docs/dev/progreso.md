# Progreso

| Fase | Estado | Notas |
|---|---|---|
| 0 Andamiaje | hecho | Proyecto uv, CI en 3 sistemas, repositorio privado. Pendiente: claves en `.env` (Mario) |
| 1 Datos | hecho | 8 manuales, guia de sintomas, politicas, 78 piezas y 40 tiempos. Validador: `uv run python -m taller_agent.data_check` |
| 2 RAG y herramientas | hecho | `rag.py`, `tools.py`, `schemas.py`, `models.py`. 127 fragmentos indexados, 25 tests sin LLM |
| 3 Bucle del agente | bloqueado | Codigo y tests con modelo falso hechos (`agent.py`, `pipeline.py`, `tracing.py`, `prompts/v1.md`). Topes de gasto hechos (`limits.py`). La clave de OpenRouter esta agotada: falta una clave con saldo. Falta comprobar con LLM real y ver las trazas en Langfuse: necesita las claves en `.env` |
| 4 Verificacion | bloqueado | Codigo y tests sin red hechos (`verifier.py`, `run_verified` en `pipeline.py`). Falta el caso documentado con traza real, que necesita clave de OpenRouter con saldo y las de Langfuse; el juez real tampoco esta probado |
| 5 Interfaz Gradio | codigo hecho | `app/app.py` y `drafts.py`, 143 tests sin red. Arranca (`uv run app/app.py`, puerto 7860). Falta probar el flujo completo en navegador con LLM real |
| 6 Bucle de mejora | pendiente | |
| 7 Memoria | pendiente | |
| 8 Pulido y entrega | pendiente | |

## Bloqueado por Mario
- Claves de OpenRouter y Langfuse en `.env`.

## Pedido por Mario (2026-12-14)
- [x] **Bloqueo de temas ajenos:** `scope.py` rechaza sin LLM lo claramente ajeno (integrado en `run_request` y `run_verified`), el prompt v1 limita el rol y C5 del juez no contesta lo ajeno. Tests en `tests/test_scope.py`. Falta el conjunto de evals con casos trampa fuera de tema (fase 6) y probarlo con LLM real.
- [x] **Mas herramientas deterministas:** `extraer_datos_peticion`, `intervalo_mantenimiento`, `armar_presupuesto` y `buscar_alternativas` en `tools.py`, y prompt v1 con el flujo corto. Sin validador previo a guardar: C1-C3 y C6 ya cubren el borrador. Falta medir el ahorro de tokens en la fase 6.
