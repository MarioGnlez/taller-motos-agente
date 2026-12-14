# Guion del video

Duracion orientativa: 6 a 7 minutos. Antes de grabar: `.env` con claves validas y saldo, indice creado (`uv run python -m taller_agent.rag`), `uv run app/app.py` abierto en el navegador y Langfuse abierto en el proyecto. Los tiempos son aproximados; el agente tarda en responder, asi que conviene recortar las esperas en el montaje.

| Tiempo | Escena | Que mostrar |
|---|---|---|
| 0:00 a 0:30 | Presentacion | El caso (taller ficticio, datos ilustrativos), que el agente solo prepara borradores y que una persona decide. Diagrama de [diagramas/arquitectura.md](diagramas/arquitectura.md) en pantalla |
| 0:30 a 1:30 | Peticion 1, mantenimiento por km | Ejemplo "Mi Yamaha MT-07 tiene 20000 km...". Interfaz: tabla de lineas (operaciones con horas, piezas con precio), totales, veredicto con C1 a C6, intentos y fuentes. Langfuse: la traza con las herramientas llamadas (`extraer_datos_peticion`, `intervalo_mantenimiento`, `armar_presupuesto`) y la puntuacion `evaluador` |
| 1:30 a 2:30 | Peticion 2, averia por sintoma | Ejemplo "La Honda CB500F chirria al frenar...". Interfaz: estado "requiere revision presencial" y observaciones sin diagnostico seguro; fuentes de `guia_sintomas.md` o del manual. Langfuse: llamada a `buscar_manual` |
| 2:30 a 3:15 | Peticion 3, consulta de pieza | Ejemplo "Teneis pastillas de freno para una Honda CB500F...". Interfaz: lineas sin mano de obra, precio y aviso de stock. Si hay una pieza sin stock, mostrar el aviso y `buscar_alternativas` en la traza |
| 3:15 a 4:15 | Correccion del verificador | Una peticion cuyo primer intento falle (elegirla en un ensayo previo; no se puede forzar). Interfaz: intentos mayor que 1 y criterio que fallo. Langfuse: dos trazas del mismo caso con `intento:1` y `intento:2`, la puntuacion `evaluador` en 0 y luego en 1, y la correccion que recibe el agente |
| 4:15 a 5:15 | Revision humana | Abrir un borrador y pulsar Aprobar; otro, editar una linea o una observacion y pulsar Editar; un tercero, comentar y pulsar Rechazar. Pestana Borradores con los estados nuevos. Langfuse: puntuacion `decision_humana` |
| 5:15 a 5:45 | Peticion fuera de alcance | Ejemplo "Podeis pintarme el deposito de mi coche...". Interfaz: aviso de peticion fuera de alcance, sin borrador. Explicar que el filtro `scope.py` la rechaza sin LLM y 0 tokens. Opcional: una peticion de motos pero de pintura o chapa, que el agente deriva a una persona |
| 5:45 a 6:30 | Cierre | Traza publica en Langfuse, resultado del bucle de mejora (tabla v1 contra v2 de [mejora/comparativa.md](mejora/comparativa.md), cuando exista) y limites: datos ilustrativos, persona siempre en el bucle |

Notas para grabar:
- No mostrar `.env` ni las claves.
- Si una peticion falla por saldo o por un tope, la interfaz muestra el mensaje en castellano; tambien vale mostrarlo una vez.
- El limite de la interfaz es de 3 peticiones por minuto: dejar pasar el tiempo entre peticiones o recortar.

## Lista de comprobacion de la entrega

- [ ] Repositorio: rama `main` actualizada, CI en verde en Ubuntu y Windows, `uv run pytest -q` y `uv run ruff check .` sin fallos.
- [ ] Repositorio: etiquetas `v1` y `v2` del agente, `CHANGELOG.md` al dia.
- [ ] Repositorio: `.env` fuera del control de versiones y sin claves en ningun fichero.
- [ ] Acceso: el repositorio privado esta compartido con quien deba corregirlo.
- [ ] Memoria: [memoria.md](memoria.md) con el apartado 7 relleno desde `docs/mejora/` (informe v1, cambios, comparativa con numeros reales) y sin marcas de "Pendiente".
- [ ] Memoria: los diagramas Mermaid se ven bien en GitHub.
- [ ] Evaluaciones: v1 y v2 ejecutadas sobre los 40 casos; `docs/mejora/informe_v1.md` y `docs/mejora/comparativa.md` generados.
- [ ] Trazas: al menos una traza por tipo de peticion (mantenimiento, averia, pieza) y una de correccion del verificador, hechas publicas en Langfuse y con la URL en el apartado 9 de la memoria.
- [ ] Video: grabado con lo del guion, subido y enlazado en el apartado 9 de la memoria.
- [ ] Interfaz: capturas en `docs/img/` y enlazadas desde el README, o retirar la frase de las capturas.
- [ ] Modelo final de OpenRouter decidido y anotado en `docs/dev/decisiones.md`.
- [ ] Curso Loop Engineering with LangChain Deep Agents completado (tarea de Mario).
