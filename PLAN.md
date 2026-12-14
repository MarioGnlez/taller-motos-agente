# PLAN.md — Proyecto 1 (opción B): Bucles alrededor de un agente

> Documento de arranque para el agente. Léelo entero antes de empezar y vuelve a él siempre que tengas dudas.
> Es la **fuente de verdad del alcance**. Si algo de aquí cambia, se anota en `docs/dev/decisiones.md`; este fichero no se reescribe salvo que lo pida Mario.

---

## 0. Cómo trabajar (instrucciones para el agente)

- Trabaja **de forma autónoma** fase a fase (sección 6). No pidas permiso para cada paso, pero **para en los puntos marcados con [PARADA HUMANA]**, deja claro qué necesitas y sigue con lo que no dependa de ello.
- **Reparto de trabajo (ahorro de tokens):** el modelo principal (Opus) planifica, decide la arquitectura y revisa. Lo complejo (implementación del agente, verificador, bucle de mejora) se delega en subagentes **Sonnet**. Lo mecánico (generar CSV, rellenar datos, formatear, renombrar, escribir tests simples) se delega en **Haiku**. No gastes Opus en tareas tontas.
- Respuestas al usuario **breves**. Nada de explicaciones largas si no las pide.
- Usa **Python 3.12+ con `uv`**. El proyecto es **multiplataforma** (ver 0.2).
- **Antes de usar una librería, comprueba su API actual** (documentación o el código instalado). DeepAgents, LangChain y Langfuse cambian a menudo, así que no te fíes de la memoria.
- **Repositorio en GitHub, privado.** En la fase 0 lo creas con `gh repo create <nombre> --private` y subes `main`. Si `gh` no está instalado o no tiene sesión iniciada, **[PARADA HUMANA]**: pide a Mario que ejecute `gh auth login` y sigue en local mientras tanto.
- **Secretos:** crea un fichero **`.env`** en la raíz, con las variables vacías listas para que Mario meta su clave de OpenRouter (y las de Langfuse), y un `.env.example` idéntico sin valores. `.env` va en `.gitignore` desde el primer commit. **Nunca** leas, imprimas ni subas el contenido de `.env`.
- Si una decisión no está cubierta aquí, elige la opción más simple que cumpla la rúbrica, **anótala en `docs/dev/decisiones.md`** y sigue.

### 0.1 Trabajo profesional
Sigue todos los pasos que seguiría un equipo serio:
- **Ramas y PR:** una rama por fase (`feat/fase-2-rag`, `fix/...`). Al terminar, abre un PR a `main` con una descripción breve (qué, por qué y cómo probarlo), espera a que la CI pase y fusiónalo con squash.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), en imperativo, cortos y en castellano. Un cambio lógico por commit.
- **Calidad:** `ruff` (lint + formato) y `pytest` mediante `pre-commit`. Type hints en el código público. `logging` en lugar de `print`. Configuración centralizada (pydantic-settings) leída de `.env`.
- **CI:** GitHub Actions que ejecuta lint y tests en **ubuntu-latest, windows-latest y macos-latest**. Los tests no llaman a APIs de pago (usa mocks o fixtures).
- **Versionado:** etiquetas `v1` y `v2` del agente para el bucle de mejora y `CHANGELOG.md` breve.
- **README** con requisitos, instalación, configuración, uso, estructura y limitaciones.

### 0.2 Multiplataforma (obligatorio)
Ahora mismo se desarrolla en **Windows**, pero tiene que funcionar igual en **Windows, Linux y macOS** sin cambiar nada:
- Rutas siempre con `pathlib`, relativas a la raíz del proyecto. Nada de rutas absolutas ni separadores escritos a mano.
- `open(..., encoding="utf-8")` siempre (en Windows el valor por defecto no es UTF-8).
- **Sin scripts `.sh`, `.bat` ni `.ps1`.** Las tareas (indexar, evaluar, lanzar la app) son scripts de Python o comandos de `uv run`, idénticos en los tres sistemas.
- `.gitattributes` con `* text=auto eol=lf`.
- Solo dependencias que tengan *wheels* para los tres sistemas. Si alguna falla en uno, cámbiala y anótalo en `decisiones.md`.
- La CI de los tres sistemas es la prueba de que esto se cumple.

### 0.3 Nada de señas típicas de IA
El código, los commits y la documentación tienen que parecer de un desarrollador cuidadoso, no generados:
- **Sin emojis** en código, commits, README, documentación ni interfaz.
- **Sin trailers ni firmas** del tipo "Generated with…" o "Co-Authored-By: Claude" en commits ni PR.
- Comentarios solo cuando explican **por qué**, nunca qué hace una línea obvia. Docstrings breves, sin relleno.
- Sin muletillas ni palabras infladas: "robusto", "potente", "sin fisuras", "integral", "cabe destacar", "en resumen", "¡Claro!", "aprovechar al máximo". Sin abusar de negritas, rayas (—) ni listas cuando una frase basta.
- Sin sobreingeniería: sin clases, capas o abstracciones que no hagan falta, sin código muerto, sin `try/except` genéricos que esconden errores y sin ficheros sobrantes (`example_usage.py`, `SUMMARY.md`, `IMPLEMENTATION_NOTES.md`…).
- Nombres coherentes. El idioma de los identificadores se decide en la fase 0 y se mantiene (recomendado: código en inglés y textos de usuario y documentación en castellano; las herramientas del agente pueden ir en castellano porque las lee el LLM).
- No repetir la misma información en varios documentos: se enlaza.
- La documentación de entrega tiene un tono directo y concreto, con datos reales del proyecto y sin frases genéricas.

---

## 1. Contexto del encargo

Asignatura del Curso de Especialización en IA y Big Data. **Opción B: Bucles alrededor de un agente.** Requisitos:

1. Completar el curso *Loop Engineering with LangChain Deep Agents* (DeepLearning.AI). **Esto lo hace Mario**; el agente no puede hacerlo.
2. Elegir una tarea de empresa **distinta de la del curso** (el curso usa un agente que se dispara desde Slack/Jira; evitar tareas de desarrollo o tickets) y construir con **DeepAgents** un agente que la resuelva, con **búsqueda en documentos (RAG) o consulta a una fuente de datos**.
3. Aplicar **al menos 3 de los 4 bucles** del curso. Obligatorios:
   - **Bucle del agente**: resuelve la tarea.
   - **Bucle de verificación**: un evaluador comprueba la salida con **criterios explícitos** y devuelve correcciones para un nuevo intento.
   - **Bucle de mejora**: analiza las **trazas de muchas ejecuciones en Langfuse**, detecta errores que se repiten y los usa para mejorar el agente.
   - *(Opcional)* **Bucle activado por eventos**.
4. Documento: uso del PLN y por qué es útil, diagrama de arquitectura y de bucles, criterios del evaluador, detalles técnicos y **resultado del bucle de mejora** (errores encontrados, cambios y comparación antes/después).
5. Interfaz para usar el agente y vídeo corto con varias ejecuciones.

**Entrega:** repositorio (documento + código), vídeo y **enlace público a varias trazas**.

### Rúbrica (orienta las prioridades)
| Criterio | Puntos | Qué hace falta para la nota máxima |
|---|---|---|
| 3a Uso del PLN | 10 | Explicar correctamente qué uso hace el agente del PLN |
| 3d Utilidad del PLN | 10 | Por qué es útil, qué tarea resuelve y **qué decisiones quedan en manos de una persona** |
| 3g Diseño | 2 | Diseño completo y correcto que cumple los requisitos de la opción B |
| 3g Tareas | 2 | **≥ 3 peticiones útiles distintas resueltas bien, y que las trazas lo muestren** |
| 3g Aplicación | 6 | **Interfaz que funciona correctamente** |

Recursos de clase:
- Práctica de agentes, donde la **etapa 4** explica los *modelos de decisión* (devuelven probabilidades, son muy baratos y útiles para clasificar o evaluar): https://effective-chainsaw-wn3grel.pages.github.io/practicas/agentes-deepagents/
- Enunciado: https://effective-chainsaw-wn3grel.pages.github.io/proyectos/proyecto1/

---

## 2. El caso: agente de presupuestos para un taller de motos

**Empresa:** un taller de motos multimarca ficticio ("Taller Motos Bahía", Cádiz).

**Problema:** los clientes escriben (web, WhatsApp, email) cosas como *"Tengo una MT-07 de 2021 con 19 800 km, me toca revisión y además chirrían los frenos delanteros, ¿cuánto me costaría?"*. Preparar el presupuesto exige mirar el manual (qué toca a esos km o qué revisar ante ese síntoma), buscar las piezas compatibles y su precio, calcular la mano de obra y aplicar las políticas. Eso le quita tiempo al mecánico.

**Qué hace el agente:** entiende la petición, saca los datos (marca, modelo, año, km y síntoma o servicio), consulta el manual (RAG), el catálogo y la tabla de tiempos, calcula el total y **genera un borrador de presupuesto**.

**Qué decide una persona (clave para la rúbrica 3d):**
- El **mecánico revisa y aprueba, edita o rechaza** cada borrador. El agente **nunca envía nada al cliente**.
- El diagnóstico definitivo siempre es presencial. El agente marca *"pendiente de revisión en taller"* cuando hay incertidumbre.
- Descuentos, excepciones de garantía y trabajos que el taller no hace los decide una persona.

### Las tres peticiones mínimas (y más) que deben verse en las trazas
1. **Mantenimiento por kilometraje** (revisión de X km de un modelo concreto).
2. **Avería por síntoma** (frenos que chirrían, ralentí inestable, cadena que hace ruido…).
3. **Consulta de pieza, precio o disponibilidad** (por ejemplo, "¿tenéis pastillas para una CB500F y cuánto valen?").
4. *(Extra)* Petición combinada (revisión + avería) y petición **fuera de alcance**, que el agente debe derivar a una persona.

---

## 3. Datos del taller (a generar en la fase 1)

**Modelos de moto reales.** Mínimo 8, variados, por ejemplo: Yamaha MT-07, Yamaha TMAX 560, Honda CB500F, Honda PCX 125, Kawasaki Z650, KTM 390 Duke, BMW R 1250 GS, Suzuki V-Strom 650. Puedes ajustar la lista, pero deben ser **modelos reales**.

**Los precios, referencias, tiempos e intervalos son ilustrativos.** Deben ser verosímiles, pero no son datos oficiales del fabricante. Indícalo en el README, en el documento y en la cabecera de cada fichero de datos.

```
data/
  manual/            # RAG: un .md por modelo (intervalos de mantenimiento por km,
                     #   capacidades, qué revisar por síntoma) + guia_sintomas.md genérica
  politicas.md       # RAG: IVA 21 %, validez del presupuesto, garantía, tarifa/hora,
                     #   "diagnóstico pendiente", trabajos que NO hace el taller
  catalogo.csv       # ref, descripcion, categoria, modelos_compatibles, precio_sin_iva, stock
  tiempos.csv        # operacion, modelo (o "generico"), horas
```

Incluye casos útiles para las pruebas: piezas **sin stock**, un modelo con pocas piezas en el catálogo y operaciones que **no hace** el taller (por ejemplo, pintura o chapa).

---

## 4. Arquitectura

### Stack
- **Agente:** `deepagents` (LangChain/LangGraph). Comprueba la API actual (`create_deep_agent` o la que corresponda).
- **LLM:** **OpenRouter** mediante la API compatible con OpenAI. **El modelo aún no está decidido** (lo decide Mario más adelante). Ponlo **configurable por variable de entorno** (`OPENROUTER_MODEL`) y, para desarrollar, usa uno barato con buen *tool calling*. Anota en `decisiones.md` cuál usaste.
- **Evaluador:** comprobaciones deterministas en Python + un LLM que hace de juez o un **modelo de decisión** (ver la práctica de clase) para los criterios semánticos. Su modelo también va en una variable aparte (`OPENROUTER_JUDGE_MODEL`).
- **RAG:** embeddings **locales** (sentence-transformers multilingüe, ligero, en CPU) + un almacén vectorial local simple (Chroma, FAISS o similar). Fragmenta por secciones del markdown y guarda metadatos (modelo, sección).
- **Observabilidad:** **Langfuse** (cloud) mediante su integración con LangChain. Cada ejecución lleva una traza con etiquetas (`version`, `tipo_peticion`, `intento`) y **puntuaciones** (resultado del evaluador y decisión humana).
- **Interfaz:** **Gradio**.
- **Gestión:** `uv`, `pytest`, `ruff`.

### Herramientas del agente
| Herramienta | Tipo | Qué hace |
|---|---|---|
| `buscar_manual(consulta, modelo?)` | RAG | Fragmentos relevantes del manual y las políticas |
| `consultar_catalogo(modelo, categoria?/texto?)` | Datos | Piezas compatibles con precio y stock |
| `consultar_tiempos(operacion, modelo)` | Datos | Horas de mano de obra |
| `calcular_total(lineas)` | Determinista | Subtotal, IVA y total. **El LLM no hace cuentas** |
| `guardar_borrador(presupuesto)` | Acción | Escribe el borrador (JSON + Markdown) en `salidas/borradores/` con estado `pendiente_revision` |

### Salida estructurada del presupuesto (esquema Pydantic)
Cliente/moto (marca, modelo, año, km), tipo de petición, líneas (pieza u operación, ref, cantidad, precio unitario, horas), subtotal, IVA, total, observaciones, `requiere_revision_presencial: bool`, `fuentes` (fragmentos del manual usados) y `estado`.

### Bucle 1 — Agente
Petición → extraer datos → plan (DeepAgents) → herramientas → borrador estructurado.

### Bucle 2 — Verificación
El evaluador recibe la petición, el borrador y las fuentes, y devuelve `{aprobado, fallos[{criterio, detalle, correccion}]}`. Si no se aprueba, **las correcciones vuelven al agente** para un nuevo intento (**máximo 2 reintentos**). Si sigue fallando, el borrador sale marcado como `no_verificado` para que lo vea una persona.

Criterios explícitos (documentarlos tal cual en la memoria):
| ID | Criterio | Cómo se comprueba |
|---|---|---|
| C1 | Cada pieza existe en el catálogo, es compatible con el modelo y su precio coincide | Código |
| C2 | Las horas de mano de obra coinciden con `tiempos.csv` | Código |
| C3 | Subtotal, IVA y total son correctos | Código |
| C4 | Las operaciones son coherentes con los km o el síntoma según el manual (no falta nada importante y no sobra nada) | LLM juez / modelo de decisión |
| C5 | No da un diagnóstico como seguro; marca la revisión presencial cuando procede; deriva lo que está fuera de alcance | Modelo de decisión |
| C6 | Avisa de las piezas sin stock y el formato está completo | Código |

### Bucle 3 — Mejora (lo más importante para la nota del documento)
1. `evals/dataset.jsonl`: **~40 peticiones** variadas (todos los tipos de la sección 2, distintos modelos y estilos de redacción, faltas de ortografía) y **casos trampa** (modelo que no está en el catálogo, pieza sin stock, síntoma ambiguo, trabajo que el taller no hace, datos incompletos). Cuando tenga sentido, añade la salida esperada mínima (por ejemplo, las operaciones obligatorias).
2. `evals/run_eval.py --version v1`: ejecuta todo el conjunto, con trazas y puntuaciones en Langfuse.
3. `evals/analyze_traces.py`: descarga las trazas y puntuaciones de Langfuse (API o SDK) y **agrupa los fallos por criterio y patrón**. Puede ayudarse de un LLM para resumir y clasificar. Genera `docs/mejora/informe_v1.md`.
4. Aplica cambios **justificados por el informe** (prompt, descripciones de herramientas, skills de DeepAgents, fragmentado del RAG…) → **v2**. Etiqueta con git (`v1`, `v2`).
5. Vuelve a ejecutar y **compara la v1 con la v2**: % aprobado a la primera, % aprobado tras reintentos, reintentos medios, fallos por criterio, coste y latencia. Tabla y gráfica (PNG) en `docs/mejora/comparativa.md`.

### Bucle 4 — Eventos (opcional, solo si sobra tiempo)
Vigilar `solicitudes/entrada/`: cuando aparece un `.txt` o `.json` nuevo, se lanza el agente y el borrador se deja para revisar. Debe ser simple y estar documentado.

### Interfaz Gradio (`app/app.py`)
- Pestaña **Nueva petición**: caja de texto y ejemplos precargados (uno por tipo).
- Muestra: el **borrador** (tabla de líneas y totales), el **veredicto del evaluador** por criterio, el **número de intentos** y las fuentes usadas.
- **Revisión humana:** botones **Aprobar / Editar / Rechazar** (con comentario). La decisión se guarda en el borrador y se envía a Langfuse como puntuación (`decision_humana`).
- Pestaña **Borradores**: lista de los pendientes y los ya revisados.
- Debe arrancar con un solo comando (`uv run app/app.py`) y gestionar los errores de API sin romperse.

---

## 5. Estructura del repositorio

```
PLAN.md                  # este fichero (no reescribir)
CLAUDE.md                # guía para futuros agentes (créalo en la fase 0)
README.md                # para humanos: qué es, instalación, uso y capturas
CHANGELOG.md
.env                     # claves de Mario (NO se sube)
.env.example
.gitignore  .gitattributes  .pre-commit-config.yaml
.github/workflows/ci.yml
pyproject.toml  uv.lock
data/                    # sección 3
src/taller_agent/
  config.py  rag.py  tools.py  schemas.py  agent.py  verifier.py  pipeline.py  tracing.py
app/app.py
evals/dataset.jsonl  run_eval.py  analyze_traces.py  resultados/
salidas/borradores/
tests/
docs/
  memoria.md             # DOCUMENTO DE ENTREGA (en castellano)
  diagramas/             # Mermaid (.md o .mmd)
  mejora/                # informes v1, v2 y comparativa
  dev/                   # documentación para agentes y desarrolladores
    arquitectura.md  decisiones.md  progreso.md  como-ejecutar.md  problemas-conocidos.md
```

---

## 6. Fases (con su definición de terminado)

**Fase 0 — Andamiaje**
- `uv init`, dependencias, `ruff`, `pytest`, `pre-commit`, `.gitignore`, `.gitattributes` y `git init`.
- `.env` (vacío, sin subir) y `.env.example` con: OPENROUTER_API_KEY, OPENROUTER_MODEL, OPENROUTER_JUDGE_MODEL, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST.
- CI de GitHub Actions (3 sistemas), repositorio **privado** en GitHub y primer push.
- Crear `CLAUDE.md` y los ficheros vacíos de `docs/dev/`.
- **[PARADA HUMANA]** pedir a Mario que meta sus claves de OpenRouter y Langfuse en `.env`. Mientras tanto, sigue con la fase 1.
- Terminado cuando: `uv run pytest` pasa (aunque sea un test trivial) y la CI está en verde en los 3 sistemas.

**Fase 1 — Datos** (en su mayor parte para Haiku)
- Generar todo `data/` según la sección 3, con un script de validación (CSV bien formados, compatibilidades coherentes con los modelos del manual).
- Terminado cuando: El script de validación pasa.

**Fase 2 — RAG y herramientas**
- Indexado y búsqueda, más las 5 herramientas con tests unitarios (sin LLM).
- Terminado cuando: Tests en verde. La búsqueda de "revisión 20000 km MT-07" devuelve la sección correcta.

**Fase 3 — Bucle del agente**
- Agente DeepAgents con las herramientas, salida estructurada y trazas en Langfuse.
- Terminado cuando: Las 3 peticiones mínimas producen borradores razonables y se ven en Langfuse.

**Fase 4 — Bucle de verificación**
- Evaluador C1–C6, reintentos con correcciones y puntuaciones en Langfuse.
- Terminado cuando: Hay al menos un caso documentado (con su traza) donde el evaluador detecta un fallo y el reintento lo corrige.

**Fase 5 — Interfaz Gradio**
- Todo lo de la sección 4 (interfaz).
- Terminado cuando: Funciona de principio a fin desde el navegador, incluida la revisión humana.

**Fase 6 — Bucle de mejora**
- Conjunto de prueba, v1, informe, cambios, v2 y comparativa.
- Terminado cuando: `docs/mejora/` tiene el informe de la v1, los cambios justificados y la comparativa con números reales (no inventados).

**Fase 7 — Documento de entrega** (`docs/memoria.md`, en castellano)
1. Introducción y caso de empresa.
2. **Uso del PLN** (3a): comprensión de texto libre del cliente, extracción de entidades (modelo, km, síntoma), recuperación semántica (RAG con embeddings), generación de texto estructurado, LLM y modelos de decisión como evaluadores. Qué hace el LLM y qué hace el código determinista, y por qué.
3. **Utilidad del PLN** (3d): por qué aquí tiene sentido (texto libre y variado, conocimiento en documentos) y dónde no (las cuentas las hace el código). **Qué decisiones quedan en manos de una persona.**
4. Arquitectura: **diagrama Mermaid** general + **diagrama de los bucles**.
5. Detalles técnicos: modelo(s), herramientas, fuentes de datos, RAG y trazas.
6. Criterios del evaluador (tabla C1–C6).
7. **Resultado del bucle de mejora**: errores encontrados, cambios y comparación antes/después.
8. Límites y trabajo futuro (los datos son ilustrativos, hay un humano siempre en el bucle, etc.).
9. Enlaces: repositorio, vídeo y **trazas públicas** ([PARADA HUMANA] Mario las hace públicas en Langfuse o, si el SDK lo permite, el agente las marca como públicas y deja la lista de URL).
- Terminado cuando: La memoria cubre los 9 puntos y los diagramas se ven bien en GitHub.

**Fase 8 — Pulido y entrega**
- README con instalación y uso, guion del vídeo en `docs/guion_video.md` (≥ 3 peticiones distintas + una corrección del verificador + revisión humana) y lista de comprobación de la entrega.
- **[PARADA HUMANA]** Mario graba el vídeo, decide el modelo final de OpenRouter y, si quiere, despliega en un Space de Hugging Face.
- *(Opcional)* Bucle 4 de eventos.

---

## 7. Documentación viva para futuros agentes (obligatoria y continua)

Mantenla **actualizada al terminar cada fase**, no al final del proyecto:

- **`CLAUDE.md`** (lo carga automáticamente cualquier agente nuevo): resumen del proyecto en 10 líneas, cómo ejecutarlo, estructura, convenciones, **estado actual y siguiente paso**, y enlaces a `PLAN.md` y `docs/dev/`. Corto y al grano.
- **`docs/dev/progreso.md`**: lista de fases con su estado (hecho / en curso / pendiente / bloqueado), qué se hizo, qué falta y lo que está bloqueado por Mario.
- **`docs/dev/decisiones.md`**: registro de decisiones (fecha, decisión, alternativas, motivo).
- **`docs/dev/arquitectura.md`**: cómo encajan los módulos y el flujo de datos, de forma más técnica que la memoria.
- **`docs/dev/como-ejecutar.md`**: comandos exactos (instalar, indexar, app, evals, tests).
- **`docs/dev/problemas-conocidos.md`**: fallos, peculiaridades de las librerías o versiones y soluciones encontradas.

Regla: **un agente nuevo que solo lea `CLAUDE.md` y `docs/dev/progreso.md` debe poder continuar el trabajo sin preguntar.**

---

## 8. Decisiones ya tomadas por Mario (no cambiar)
- Opción B. Tarea: presupuestos para un taller de motos. **Modelos de moto reales.**
- LLM vía **OpenRouter**; **el modelo concreto se decide más adelante** (configurable).
- Interfaz **Gradio**. Observabilidad **Langfuse**. Framework **DeepAgents**.
- El bucle de eventos es opcional y va al final.
- Multiplataforma (Windows, Linux y macOS). Repositorio **privado** en GitHub.
- Trabajo profesional y sin señas típicas de IA (secciones 0.1 y 0.3).

## 9. Lo que necesitas de Mario (resumen de paradas humanas)
1. Sesión de `gh` iniciada (`gh auth login`) si no lo está.
2. Claves en `.env` (OpenRouter y Langfuse).
3. Elegir el modelo final de OpenRouter.
4. Hacer públicas las trazas en Langfuse (si no se puede por SDK).
5. Completar el curso Loop Engineering, grabar el vídeo y, si quiere, el Space de Hugging Face.
