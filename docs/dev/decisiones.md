# Decisiones

| Fecha | Decision | Alternativas | Motivo |
|---|---|---|---|
| 2026-12-14 | Codigo en ingles, textos y documentacion en castellano | Todo en castellano | Recomendacion del plan (0.3) |
| 2026-12-14 | hatchling como backend de build, layout `src/` | setuptools | Ligero y sin configuracion extra |
| 2026-12-14 | pre-commit con hooks locales que llaman a `uv run` | Repos remotos de ruff | Una sola version de ruff, la del lockfile |
| 2026-12-14 | Validador de datos como modulo `taller_agent.data_check` con test | Script suelto en scripts/ | Se ejecuta igual en los tres sistemas y la CI lo comprueba |
| 2026-12-14 | Embeddings con paraphrase-multilingual-MiniLM-L12-v2 y Chroma en `.chroma/` con distancia coseno | Otros modelos mas grandes; FAISS | Multilingue, ligero y corre en CPU |
| 2026-12-14 | `search()` extrae km_min/km_max de los fragmentos y prioriza el intervalo que contiene el kilometraje de la consulta | Solo similitud semantica | Los embeddings no comparan cifras y "20000 km" no encontraba el intervalo de 18000 km |
| 2026-12-14 | macOS soportado solo en Apple Silicon (arm64) | Intel | `onnxruntime`, dependencia de Chroma, no publica ruedas para macOS Intel |
| 2026-12-14 | Importe de linea = cantidad * precio + horas * 48, redondeado a 2 decimales antes de sumar | Redondear solo el total | Los totales cuadran con lo que se ve en cada linea |
| 2026-12-14 | Tipo de peticion como puntuacion categorica en Langfuse, version e intento como etiquetas y atributo `version` | Etiqueta de tipo al inicio | El tipo solo se conoce tras la ejecucion y las etiquetas se fijan antes |
| 2026-12-14 | Peticion de Mario: el agente rechaza lo que no sea de motos del taller y se anaden herramientas deterministas para tareas mecanicas | Dejarlo todo al LLM | Menos tokens, resultados fiables y limite de uso claro. Detalle en progreso.md |
| 2026-12-14 | Topes por ejecucion en capas: `recursion_limit`, callback `RunGuard` (llamadas, tokens, tiempo), `max_tokens` y timeout por llamada, y comprobacion de saldo de la clave antes de ejecutar (falla cerrando) | Confiar en el limite por defecto de deepagents | Una peticion real corrio 17 min y gasto unos 20 USD; deepagents compila el grafo con `recursion_limit` 9999. El tope de tokens acumulados cubre los contextos de 1M tokens. Los subagentes `task` y el sistema de ficheros de deepagents siguen activos: desactivarlos exige registrar un `HarnessProfile` global; los topes los cubren. |
| 2026-12-14 | El juez evalua C4 y C5 en una sola llamada y solo si C1, C2, C3 y C6 pasan; salida estructurada por function calling | Un juez por criterio; juez siempre | Menos coste, y los fallos deterministas son baratos y mas fiables. Function calling porque lo soportan mas modelos de OpenRouter que json_schema |
| 2026-12-14 | Sin `OPENROUTER_JUDGE_MODEL` el juez usa el modelo del agente, con aviso en el log | Fallar | No bloquea la configuracion minima; un juez distinto es preferible cuando haya clave |
| 2026-12-14 | Los reintentos reenvian al agente el borrador anterior ademas de las correcciones | Solo las correcciones | El agente arranca sin memoria y "linea 2, precio 6.50" no significa nada sin el borrador |
| 2026-12-14 | Tope global por peticion: `RunGuard` compartido con `MAX_TOKENS_PER_REQUEST` (250000) y llamadas y segundos escalados por numero de intentos; cada llamada conserva su tope propio | Solo topes por ejecucion | Los reintentos multiplicaban el coste. Si se agota entre intentos no se reintenta (sale `no_verificado`); si se agota dentro de una llamada, se propaga `BudgetExceeded` |
| 2026-12-14 | Una linea con `ref` es pieza y sin `ref` con horas es operacion; mezclar ambas falla en C2 | Heuristicas por descripcion | Es la convencion del prompt v1 y permite validar sin LLM |

