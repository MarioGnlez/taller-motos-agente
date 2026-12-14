# Problemas conocidos

- Incidente 2026-12-14: una peticion real sin topes corrio 17 minutos y agoto 20 USD de la clave de OpenRouter. No se identifico la causa exacta (probable bucle de llamadas al modelo). Desde entonces `limits.py` aplica topes de pasos, llamadas, tokens, tiempo y saldo. Antes de cualquier prueba real hay que ver el uso de la primera ejecucion en los logs.
- Los subagentes `task` y el sistema de ficheros de deepagents siguen activos; quitarlos exige registrar un `HarnessProfile` global. La herencia de callbacks a subagentes solo esta probada con modelos falsos.
- `BudgetExceeded` no se debe reintentar en el bucle de verificacion.
- Con una clave sin limite, la comprobacion de saldo no protege.
- macOS no se prueba en la CI (decision del 2026-12-14). Si se usa en macOS, solo Apple Silicon: `onnxruntime`, dependencia de Chroma, no publica ruedas para macOS Intel.
