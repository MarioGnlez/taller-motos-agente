# Arquitectura

El diseno de referencia esta en la seccion 4 de [PLAN.md](../../PLAN.md). Estado actual:

- `config.py`: rutas (`DATA_DIR`, `CHROMA_DIR`, `DRAFTS_DIR`), tarifa e IVA y variables de `.env`.
- `models.py`: resuelve nombres de modelo libres ("mt07", "yamaha mt 07") al nombre canonico.
- `rag.py`: fragmenta `data/manual/` y `data/politicas.md` por encabezados, indexa en Chroma y busca con filtro por modelo y prioridad por kilometraje.
- `schemas.py`: modelos Pydantic del presupuesto.
- `tools.py`: las cinco herramientas como funciones puras (`*_fn`) y su envoltorio `@tool` para el agente.
- `data_check.py`: validacion de `data/`.

Agente, verificador y trazas se anaden en las fases 3 y 4.
