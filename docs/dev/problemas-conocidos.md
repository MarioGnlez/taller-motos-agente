# Problemas conocidos

- La CI de macOS puede quedarse sin runner por saturacion de GitHub ("The job was not acquired by Runner of type hosted"). El trabajo se cancela sin ejecutar pasos; se resuelve relanzando el job.
- macOS Intel no esta soportado: `onnxruntime` no tiene ruedas para esa plataforma (ver decisiones.md).
- Incidente 2026-12-14: una peticion real sin topes corrio 17 minutos y agoto 20 USD de la clave de OpenRouter. No se identifico la causa exacta (probable bucle de llamadas al modelo). Desde entonces `limits.py` aplica topes de pasos, llamadas, tokens, tiempo y saldo. Antes de cualquier prueba real hay que ver el uso de la primera ejecucion en los logs.
- Los subagentes `task` y el sistema de ficheros de deepagents siguen activos; quitarlos exige registrar un `HarnessProfile` global. La herencia de callbacks a subagentes solo esta probada con modelos falsos.
- `BudgetExceeded` no se debe reintentar en el bucle de verificacion.
- Con una clave sin limite, la comprobacion de saldo no protege.
