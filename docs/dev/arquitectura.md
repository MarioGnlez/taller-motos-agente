# Arquitectura

El diseno de referencia esta en la seccion 4 de [PLAN.md](../../PLAN.md). Estado actual:

- `config.py`: rutas (`DATA_DIR`, `CHROMA_DIR`, `DRAFTS_DIR`), tarifa e IVA y variables de `.env`.
- `models.py`: resuelve nombres de modelo libres ("mt07", "yamaha mt 07") al nombre canonico.
- `rag.py`: fragmenta `data/manual/` y `data/politicas.md` por encabezados, indexa en Chroma y busca con filtro por modelo y prioridad por kilometraje.
- `schemas.py`: modelos Pydantic del presupuesto.
- `tools.py`: las cinco herramientas como funciones puras (`*_fn`) y su envoltorio `@tool` para el agente.
- `data_check.py`: validacion de `data/`.

- `agent.py`: `build_agent(version)` con `create_deep_agent`, las herramientas y `response_format=Presupuesto`; el prompt de cada version vive en `prompts/<version>.md`.
- `pipeline.py`: `run_request()` y CLI (`uv run python -m taller_agent.pipeline "peticion"`); errores propios `ConfigError` y `AgentApiError`.
- `tracing.py`: handler de Langfuse (None sin claves), etiquetas de version e intento y puntuaciones.

- `verifier.py`: evaluador C1-C6. `verify(texto, borrador, juez)` devuelve un `Veredicto` (`aprobado`, `fallos[{criterio, detalle, correccion}]`). `build_llm_judge()` crea el juez real; en los tests se inyecta uno falso.
- `pipeline.py` anade `run_verified()`, el bucle de verificacion, y el CLI lo usa.

## Criterios del evaluador

| ID | Criterio | Como se comprueba |
|---|---|---|
| C1 | Cada pieza existe en el catalogo, es compatible con el modelo y su precio coincide | Codigo |
| C2 | Las horas de mano de obra coinciden con `tiempos.csv` (especifico del modelo o generico) | Codigo |
| C3 | Subtotal, IVA y total son correctos (se recalculan con la logica de `calcular_total`) | Codigo |
| C4 | Las operaciones son coherentes con los km o el sintoma segun el manual (no falta nada importante y no sobra nada) | LLM juez |
| C5 | No da un diagnostico como seguro; marca la revision presencial cuando procede; deriva lo que esta fuera de alcance | LLM juez |
| C6 | Avisa de las piezas sin stock y el formato esta completo (marca y modelo, fuentes no vacias si hay lineas, estado pendiente_revision) | Codigo |

## Bucle de verificacion

1. `run_verified(texto)` ejecuta `run_request`.
2. `verify` aplica C1, C2, C3 y C6. Si hay fallos, se devuelven sin llamar al juez.
3. Si pasan, el juez (una llamada, con la peticion, el borrador y los fragmentos del manual) evalua C4 y C5.
4. Cada intento puntua `evaluador` (1 o 0) en su traza de Langfuse, con el numero de intento como etiqueta.
5. Si no se aprueba, las correcciones y el borrador anterior vuelven al agente. Maximo 2 reintentos.
6. Tras el ultimo intento fallido, el borrador sale con estado `no_verificado` y los fallos en `observaciones`.

Un `RunGuard` compartido por agente, juez y reintentos aplica el tope de la peticion (`MAX_TOKENS_PER_REQUEST`). `BudgetExceeded` se propaga sin reintentar; si el tope de tokens se agota entre intentos, no se reintenta y el borrador sale `no_verificado`.
