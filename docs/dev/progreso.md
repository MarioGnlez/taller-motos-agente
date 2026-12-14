# Progreso

| Fase | Estado | Notas |
|---|---|---|
| 0 Andamiaje | hecho | Proyecto uv, CI en 3 sistemas, repositorio privado. Pendiente: claves en `.env` (Mario) |
| 1 Datos | hecho | 8 manuales, guia de sintomas, politicas, 78 piezas y 40 tiempos. Validador: `uv run python -m taller_agent.data_check` |
| 2 RAG y herramientas | hecho | `rag.py`, `tools.py`, `schemas.py`, `models.py`. 127 fragmentos indexados, 25 tests sin LLM |
| 3 Bucle del agente | bloqueado | Codigo y tests con modelo falso hechos (`agent.py`, `pipeline.py`, `tracing.py`, `prompts/v1.md`). Topes de gasto hechos (`limits.py`). La clave de OpenRouter esta agotada: falta una clave con saldo. Falta comprobar con LLM real y ver las trazas en Langfuse: necesita las claves en `.env` |
| 4 Verificacion | bloqueado | Codigo y tests sin red hechos (`verifier.py`, `run_verified` en `pipeline.py`). Falta el caso documentado con traza real, que necesita clave de OpenRouter con saldo y las de Langfuse; el juez real tampoco esta probado |
| 5 Interfaz Gradio | pendiente | |
| 6 Bucle de mejora | pendiente | |
| 7 Memoria | pendiente | |
| 8 Pulido y entrega | pendiente | |

## Bloqueado por Mario
- Claves de OpenRouter y Langfuse en `.env`.

## Pendiente pedido por Mario (2026-12-14)
- **Bloqueo de temas ajenos:** el agente no responde nada que no tenga que ver con motos del taller. Una pregunta fuera de tema (cultura general, codigo, otros vehiculos, etc.) recibe una negativa breve y no llama a ninguna herramienta ni al LLM mas de lo imprescindible. Debe cubrirse en el prompt, en una comprobacion previa barata en `pipeline.py` y en los criterios C5 y el conjunto de evals (casos trampa fuera de tema). Aplica tambien al evaluador y a los subagentes. Fase 3 y 4.
- **Mas herramientas deterministas:** mover al codigo las tareas mecanicas para gastar menos tokens y que salgan siempre bien. Candidatas: normalizar el modelo y extraer el kilometraje del texto, elegir el intervalo de mantenimiento segun los km, resolver una operacion al nombre de `tiempos.csv`, montar las lineas del presupuesto a partir de operaciones y piezas, comprobar stock y alternativas compatibles, y validar el presupuesto (C1-C3 y C6) antes de guardarlo. Fase 3 y 4, medir el ahorro en la fase 6.
