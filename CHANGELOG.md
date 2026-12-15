# Changelog

## Sin publicar
- Agente v2 (por defecto): prompt con dos reglas nuevas (`fuentes` siempre que haya lineas; consulta simple de pieza sin revision presencial). Evaluaciones v1 y v2 sobre 40 casos en `docs/mejora/`: aprobado a la primera de 82,5 % a 95 %.
- Vista de cliente y vista de taller separadas en la interfaz; triaje del chat con una llamada pequena al modelo y validacion en codigo.
- `OPENROUTER_PAID_API_KEY` opcional, con prioridad sobre la gratuita; regla `derivacion_ok` de la evaluacion corregida.
- Documentacion de entrega: memoria, diagramas, guion del video y README completo.
- Evaluaciones: dataset de 40 casos, `run_eval.py`, `analyze_traces.py` y `comparar.py`, con topes de gasto por lote (`--yes`, `--max-usd`, `--resume`, `--dry-run`).
- Interfaz Gradio con revision humana (aprobar, editar o rechazar) y lista de borradores.
- Filtro de alcance sin LLM y herramientas deterministas (`extraer_datos_peticion`, `intervalo_mantenimiento`, `buscar_alternativas`, `armar_presupuesto`).
- Bucle de verificacion: evaluador C1 a C6 con hasta 2 reintentos.
- Topes de gasto por ejecucion y por peticion en `limits.py`, tras un incidente con una clave sin limites.
- Agente DeepAgents con prompt v1, trazas y puntuaciones en Langfuse.
- RAG con embeddings locales y Chroma, y herramientas del taller.
- Datos ilustrativos: 8 manuales, politicas, 78 piezas y 40 tiempos.
- CI en Ubuntu y Windows (macOS retirado por falta de capacidad de los runners).
- Andamiaje del proyecto: uv, ruff, pytest y pre-commit.
