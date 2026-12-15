# Arquitectura

El diseno de referencia esta en la seccion 4 de [PLAN.md](../../PLAN.md). Estado actual:

- `config.py`: rutas (`DATA_DIR`, `CHROMA_DIR`, `DRAFTS_DIR`), tarifa e IVA y variables de `.env`.
- `models.py`: resuelve nombres de modelo libres ("mt07", "yamaha mt 07") al nombre canonico.
- `rag.py`: fragmenta `data/manual/` y `data/politicas.md` por encabezados, indexa en Chroma y busca con filtro por modelo y prioridad por kilometraje.
- `schemas.py`: modelos Pydantic del presupuesto.
- `tools.py`: las herramientas como funciones puras (`*_fn`) y, salvo guardar el borrador, su envoltorio `@tool` para el agente. Deterministas anadidas: `extraer_datos_peticion`, `intervalo_mantenimiento` (usa `rag.interval_chunk`), `buscar_alternativas` y `armar_presupuesto`, que monta las lineas con precios y horas reales y devuelve totales y avisos.
- `scope.py`: `clasificar_peticion(texto)` decide sin LLM si la peticion trata de motos; `presupuesto_fuera_de_alcance()` construye el borrador vacio de un rechazo.
- `tools.separar_lineas()`: reparte las lineas en piezas y mano de obra solo para mostrarlas (una linea con ref o precio es pieza, una con horas es mano de obra, una con ambas sale en las dos); `calcular_total_fn` no cambia y el Markdown del borrador usa la misma separacion.
- `data_check.py`: validacion de `data/`.

- `agent.py`: `build_agent(version)` con `create_deep_agent`, las herramientas y `response_format=Presupuesto`; el prompt de cada version vive en `prompts/<version>.md`.
- `pipeline.py`: `run_request()` y CLI (`uv run python -m taller_agent.pipeline "peticion"`); errores propios `ConfigError` y `AgentApiError`.
- `context.py`: contexto precalculado sin LLM. `analizar()` deduce por reglas el tipo de peticion (mantenimiento, averia, consulta_pieza, combinada, otro) y `construir_contexto()` ejecuta las funciones puras (datos, intervalo, piezas con su stock, `armar_presupuesto`, alternativas y, solo si hay duda, fragmentos del manual) y lo entrega en el primer mensaje al agente. `normalizar_borrador()` corrige en codigo precios, horas, totales y avisos de stock del borrador devuelto.
- `ratelimit.py`: `RequestGate` (cubo de fichas por minuto y contador diario persistente) como `rate_limiter` del modelo, y reintento de 429 (`call_with_429_retry`). `llm_cache.py`: `SQLiteCache` de LangChain en disco. `agent.build_chat_model` los conecta al modelo del agente y del juez.
- `tracing.py`: handler de Langfuse (None sin claves), etiquetas de version e intento y puntuaciones.

- `verifier.py`: evaluador C1-C6. `verify(texto, borrador, juez)` devuelve un `Veredicto` (`aprobado`, `fallos[{criterio, detalle, correccion}]`). `build_llm_judge()` crea el juez real; en los tests se inyecta uno falso.
- `pipeline.py` anade `run_verified()`, el bucle de verificacion, y el CLI lo usa. Antes de nada consulta `scope.py`: si la peticion es claramente ajena devuelve un borrador `fuera_de_alcance` con `fuera_de_alcance=True`, 0 tokens y sin agente, juez ni comprobacion de saldo.

## Criterios del evaluador

| ID | Criterio | Como se comprueba |
|---|---|---|
| C1 | Cada pieza existe en el catalogo, es compatible con el modelo y su precio coincide | Codigo |
| C2 | Las horas de mano de obra coinciden con `tiempos.csv` (especifico del modelo o generico) | Codigo |
| C3 | Subtotal, IVA y total son correctos (se recalculan con la logica de `calcular_total`) | Codigo |
| C4 | Las operaciones son coherentes con los km o el sintoma segun el manual (no falta nada importante y no sobra nada) | Codigo en mantenimiento puro con modelo y km (las operaciones del intervalo estan todas y no sobra ninguna); LLM juez en el resto |
| C5 | No da un diagnostico como seguro; marca la revision presencial cuando procede; deriva lo que esta fuera de alcance y no contesta lo ajeno a las motos | Codigo en mantenimiento o consulta de pieza puros con datos completos (no hay diagnostico); LLM juez en averias, combinadas, datos incompletos y modelos desconocidos. Lo ajeno a las motos lo corta `scope.py` antes |
| C6 | Avisa de las piezas sin stock y el formato esta completo (marca y modelo, fuentes no vacias si hay lineas, estado pendiente_revision) | Codigo |

## Bucle de verificacion

0. Rechazo por alcance (sin LLM) si la peticion no trata de motos.
1. `run_verified(texto)` ejecuta `run_request`.
2. `verify` aplica C1, C2, C3 y C6. Si hay fallos, se devuelven sin llamar al juez.
3. Si pasan, `JUDGE_MODE=auto` intenta resolver C4 y C5 en codigo (casos claros). Si hay ambiguedad, el juez (una llamada, con la peticion, el borrador y los fragmentos del manual) evalua C4 y C5. Si C4 en codigo detecta operaciones que faltan, devuelve el fallo concreto sin llamar al juez.
4. Cada intento puntua `evaluador` (1 o 0) en su traza de Langfuse, con el numero de intento como etiqueta.
5. Si no se aprueba, las correcciones y el borrador anterior vuelven al agente. Maximo 2 reintentos.
6. Tras el ultimo intento fallido, el borrador sale con estado `no_verificado` y los fallos en `observaciones`.

Un `RunGuard` compartido por agente, juez y reintentos aplica el tope de la peticion (`MAX_TOKENS_PER_REQUEST`). `BudgetExceeded` se propaga sin reintentar; si el tope de tokens se agota entre intentos, no se reintenta y el borrador sale `no_verificado`.

## Llamadas al modelo por peticion

Camino normal: 1 llamada del agente (contexto precalculado, sin herramientas) y 0 del juez. Averia, combinada o datos incompletos: 1 mas del juez. Fuera de alcance: 0. Triaje del chat: 0 llamadas si las reglas deciden, y 1 llamada pequena por mensaje ambiguo o incompleto (`TRIAGE_MODE=reglas` la evita). Cada reintento del bucle de verificacion suma una llamada del agente y el juez solo vuelve a llamarse si los fallos deterministas han desaparecido. El guardado del borrador lo hace el codigo (la interfaz o el CLI), no el agente.

## Interfaz (`app/app.py`)

Chat a la izquierda (pestanas Chat y Borradores) y panel del presupuesto con la revision humana a la derecha. Cada mensaje pasa por el triaje de `triage.py`: `sin_modelo` decide por reglas lo evidente (ajeno claro con `scope.clasificar_peticion`; peticion completa e inequivoca en un solo mensaje, con `context.analizar`) y, si es ambiguo o incompleto, `con_modelo` hace una llamada pequena (400 tokens, salida estructurada `SalidaTriaje`: accion ayudar, preguntar o rechazar, respuesta, datos, peticion_resumida, faltan) que lee los ultimos 6 mensajes recortados. El modelo solo propone: `validar_ayuda` comprueba en codigo que el modelo de moto existe, que hay motivo (ni vacio ni una palabra generica como "averia") y que hay km si es mantenimiento; si no, el `ayudar` se convierte en pregunta. Si la llamada falla (429, tope diario, red, JSON invalido) se usan las reglas estrictas y se avisa por log. Modos con `TRIAGE_MODE`: `auto` (defecto), `siempre`, `reglas` (nunca llama al modelo). El triaje usa el mismo limitador, contador diario, cache y `RunGuard` que el agente. El estado del chat (`gr.State`) guarda el texto acumulado (memoria de lo ya dicho para las reglas) y los ultimos turnos; con `listo` el agente recibe la `peticion_resumida` (o el texto acumulado si el triaje fue por reglas) y tras generar el borrador se vacia. Si el modelo de triaje rechaza (moto fuera del catalogo o tema ajeno), el chat responde y no llama al agente. El manejador del chat es un generador: respuesta inicial, mensaje de progreso y resumen final (`chat_summary`). Los botones de revision solo se activan con un borrador abierto, ya sea recien generado o abierto desde la lista.
