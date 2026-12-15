# Problemas conocidos

- Incidente 2026-12-14: una peticion real sin topes corrio 17 minutos y agoto 20 USD de la clave de OpenRouter. Causa: el agente llamo en bucle a la herramienta `guardar_borrador` (739 borradores identicos en 17 minutos, unos 45 por minuto). Desde entonces el guardado lo hace el codigo y no una herramienta del agente. Desde entonces `limits.py` aplica topes de pasos, llamadas, tokens, tiempo y saldo. Antes de cualquier prueba real hay que ver el uso de la primera ejecucion en los logs.
- Los subagentes `task` y el sistema de ficheros de deepagents siguen activos; quitarlos exige registrar un `HarnessProfile` global. La herencia de callbacks a subagentes solo esta probada con modelos falsos.
- `BudgetExceeded` no se debe reintentar en el bucle de verificacion.
- Con una clave sin limite, la comprobacion de saldo no protege.
- macOS no se prueba en la CI (decision del 2026-12-14). Si se usa en macOS, solo Apple Silicon: `onnxruntime`, dependencia de Chroma, no publica ruedas para macOS Intel.
- Claves gratuitas: el contador diario es local (por proceso y fichero) y cuenta cada intento, reintentos de 429 incluidos; si se comparte la clave con otra aplicacion, el tope real puede alcanzarse antes que el local. El cuerpo exacto de los 429 de OpenRouter no esta comprobado con respuestas reales.
- deepagents anade sus propias herramientas (planificacion, ficheros, subagentes); el prompt pide no usarlas, pero un modelo real podria gastar llamadas en ellas. Solo esta comprobado el flujo con modelo falso (una llamada).
- La cache en disco repite la misma respuesta: para evaluar un cambio de prompt o de modelo hay que desactivarla (`LLM_CACHE=false`).
- Los modelos `:free` de OpenRouter devuelven 429 `upstream_provider_shared_pool` cuando el proveedor esta saturado; no cuenta en el limite diario de la clave. Cambiar `OPENROUTER_MODEL` a otro modelo gratuito o reintentar mas tarde.
- Con el modelo gratuito, el borrador sale con `cliente` igual a la cadena "None" y el modelo repetido en `moto.modelo` ("Yamaha MT-07" con marca "Yamaha"); pendiente de normalizar en `normalizar_borrador`.
