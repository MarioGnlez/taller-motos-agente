# Progreso

| Fase | Estado | Notas |
|---|---|---|
| 0 Andamiaje | hecho | Proyecto uv, CI en 3 sistemas, repositorio privado. Pendiente: claves en `.env` (Mario) |
| 1 Datos | hecho | 8 manuales, guia de sintomas, politicas, 78 piezas y 40 tiempos. Validador: `uv run python -m taller_agent.data_check` |
| 2 RAG y herramientas | hecho | `rag.py`, `tools.py`, `schemas.py`, `models.py`. 127 fragmentos indexados, 25 tests sin LLM |
| 3 Bucle del agente | bloqueado | Codigo y tests con modelo falso hechos (`agent.py`, `pipeline.py`, `tracing.py`, `prompts/v1.md`). Topes de gasto hechos (`limits.py`). La clave de OpenRouter esta agotada: falta una clave con saldo. Falta comprobar con LLM real y ver las trazas en Langfuse: necesita las claves en `.env` |
| 4 Verificacion | bloqueado | Codigo y tests sin red hechos (`verifier.py`, `run_verified` en `pipeline.py`). Falta el caso documentado con traza real, que necesita clave de OpenRouter con saldo y las de Langfuse; el juez real tampoco esta probado |
| 5 Interfaz Gradio | codigo hecho | `app/app.py` (chat con panel de presupuesto y revision, rediseno del 2026-12-15) y `drafts.py`, 254 tests sin red. Triaje del chat con modelo pequeno y validacion en codigo (`triage.py`, 2026-12-15), sin probar con LLM real. Arranca (`uv run app/app.py`, puerto 7860). Falta probar el flujo completo en navegador con LLM real |
| 6 Bucle de mejora | pendiente | |
| 7 Memoria | borrador escrito | `docs/memoria.md` con los 9 puntos y los diagramas en `docs/diagramas/`. El punto 7 (bucle de mejora) y los enlaces del punto 9 quedan marcados como pendientes: se rellenan con `docs/mejora/` tras ejecutar las evals con LLM real |
| 8 Pulido y entrega | borrador escrito | README completo, `docs/guion_video.md` con lista de comprobacion y `CHANGELOG.md`. Falta: capturas de la interfaz, video, trazas publicas y modelo final (Mario). El bucle de eventos opcional no se ha hecho |

## Optimizar peticiones para claves gratuitas
- [x] Contexto precalculado (`context.py`), prompt v1 para una sola llamada, `normalizar_borrador`, limitador por minuto y contador diario (`ratelimit.py`), gestion de 429, cache en disco (`llm_cache.py`), `JUDGE_MODE`, `LLM_BASE_URL` con saldo cacheado y `run_eval` con estimacion de peticiones. Medido con modelo falso: camino normal 1 llamada del agente y 0 del juez; fuera de alcance 0. Sin comprobar con un modelo real (`:free`).

- [x] Triaje del chat con LLM (`triage.py`, `TRIAGE_MODE`): reglas en lo evidente, 1 llamada pequena en lo ambiguo, validacion en codigo y caida a reglas si falla. Reglas de motivo ampliadas (cambiar frenos, aceite, cadena, bateria...) y "averia" sola nunca basta. Conversacion tipica con falsos: mensaje completo 0 llamadas de triaje; dos turnos (frenos, luego modelo) 2 de triaje mas 1 del agente. Sin probar con un modelo real.

## Primera ejecucion real (2026-12-15)
Peticion de mantenimiento (MT-07, 19800 km) con `nvidia/nemotron-3.5-super-vl:free`: 1 llamada real al modelo, C1-C6 en ok, 0 USD, sin trazas (faltan las claves de Langfuse). Quedan por probar averia, pieza, combinada y fuera de alcance.

## Bloqueado por Mario
- Claves de OpenRouter (con saldo) y Langfuse en `.env`.
- Decidir el modelo final, grabar el video y hacer publicas las trazas.
- Con las claves: ejecutar la v1, analizar, hacer la v2, comparar y rellenar el punto 7 de la memoria.

## Pedido por Mario (2026-12-14)
- [x] **Bloqueo de temas ajenos:** `scope.py` rechaza sin LLM lo claramente ajeno (integrado en `run_request` y `run_verified`), el prompt v1 limita el rol y C5 del juez no contesta lo ajeno. Tests en `tests/test_scope.py`. Falta el conjunto de evals con casos trampa fuera de tema (fase 6) y probarlo con LLM real.
- [x] **Mas herramientas deterministas:** `extraer_datos_peticion`, `intervalo_mantenimiento`, `armar_presupuesto` y `buscar_alternativas` en `tools.py`, y prompt v1 con el flujo corto. Sin validador previo a guardar: C1-C3 y C6 ya cubren el borrador. Falta medir el ahorro de tokens en la fase 6.

## Interfaz en dos vistas (2026-12-15)
- [x] `app/app.py` separa la **vista de cliente** (chat y presupuesto en solo lectura, sin evaluador ni botones de decision) de la **vista de taller** (contadores, cola de borradores con filtro, edicion y Aprobar/Guardar cambios/Rechazar). Cada vista tiene cabecera y color propios. La vista de taller no tiene acceso con contrasena: queda pendiente si se despliega fuera de local.
- [x] Fallos reales con el modelo gratuito corregidos: respuestas cortadas por `max_tokens` (el modelo razona antes de contestar; topes de salida subidos y la cache no guarda respuestas cortadas) y juez sin veredicto (C4 y C5 quedan "no evaluado").

## Evaluaciones v1 y v2 (2026-12-15)
- La clave de pago (`OPENROUTER_PAID_API_KEY`, prioridad sobre la gratuita) tiene en su cuenta bloqueados los modelos gratuitos (ajuste de privacidad de OpenRouter). Las evaluaciones usan `deepseek/deepseek-v4-flash-0731`, elegido tras probarlo con una peticion combinada contra `qwen/qwen3.7-flash` (18 s con juez operativo, frente a 60 s y juez sin veredicto).
- Rama `feat/evaluacion-v1-v2`: v1 ejecutada sobre 25 de 40 casos (resultados en `evals/resultados/v1/`, informe en `docs/mejora/informe_v1.md`). Sin v2. Memoria, README, video y capturas actualizados.
- Trazas para hacer publicas en Langfuse (URL en el apartado 9 de la memoria): e01 mantenimiento, e11 averia, e24 pieza, e28 y e22 con correccion del verificador.
