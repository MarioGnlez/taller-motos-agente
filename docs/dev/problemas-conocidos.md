# Problemas conocidos

- La CI de macOS puede quedarse sin runner por saturacion de GitHub ("The job was not acquired by Runner of type hosted"). El trabajo se cancela sin ejecutar pasos; se resuelve relanzando el job.
- macOS Intel no esta soportado: `onnxruntime` no tiene ruedas para esa plataforma (ver decisiones.md).
