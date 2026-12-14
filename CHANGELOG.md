# Changelog

## Sin publicar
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
