# Memoria: agente de presupuestos para un taller de motos

Proyecto de la opcion B (bucles alrededor de un agente). Los datos del taller son ilustrativos: precios, referencias, tiempos e intervalos de mantenimiento no proceden de ningun fabricante.

Estado de este documento: las evaluaciones v1 y v2 se ejecutaron con un LLM real sobre los 40 casos (apartado 7). No hay ninguna cifra inventada y las limitaciones de la comparacion estan dichas.

## 1. Introduccion y caso

Taller Motos Bahia (Cadiz) es un taller multimarca ficticio. Los clientes escriben por web, WhatsApp o correo cosas como "Tengo una MT-07 de 2021 con 19 800 km, me toca revision y ademas chirrian los frenos delanteros, cuanto me costaria?". Para contestar, un mecanico tiene que mirar el manual (que toca a esos km o que revisar ante ese sintoma), buscar las piezas compatibles y su precio, sumar la mano de obra y aplicar las politicas. Ese trabajo le quita tiempo al taller.

El agente recibe la peticion, extrae los datos de la moto, consulta el manual, el catalogo y los tiempos, calcula el total con codigo y deja un borrador de presupuesto en `salidas/borradores/`. Un verificador comprueba el borrador con seis criterios y, si falla, devuelve correcciones al agente para un nuevo intento (hasta 2 reintentos). Un mecanico aprueba, edita o rechaza cada borrador en una interfaz Gradio. El agente nunca envia nada al cliente.

Tipos de peticion que atiende: mantenimiento por kilometraje, averia por sintoma, consulta de pieza, peticion combinada y peticion fuera de alcance (que deriva a una persona).

## 2. Uso del PLN

El proyecto usa PLN en cinco puntos. Para cada uno se indica el componente y que parte la hace un modelo y cual el codigo.

| Tarea de PLN | Donde | Quien la hace |
|---|---|---|
| Comprension de texto libre | El cliente escribe con erratas, abreviaturas ("la tmax", "12 mil") y mezclando temas | El LLM del agente (`prompts/v1.md`) |
| Extraccion de entidades (marca, modelo, anio, km, sintoma o servicio) | Primer paso del agente | El LLM rellena el borrador estructurado; `extraer_datos_peticion` (expresiones regulares y `models.py`) da una primera lectura de marca, modelo, anio y km |
| Recuperacion semantica | `buscar_manual` sobre `data/manual/` y `data/politicas.md` | Embeddings locales `paraphrase-multilingual-MiniLM-L12-v2` y Chroma |
| Generacion estructurada | El borrador sale como objeto `Presupuesto` (Pydantic) mediante `response_format` de DeepAgents | El LLM, validado por el esquema |
| Evaluacion semantica | Criterios C4 y C5 | En codigo si el caso es claro (mantenimiento o consulta de pieza puros con datos completos) y, si hay duda, un LLM juez (`OPENROUTER_JUDGE_MODEL`) con salida estructurada por function calling; `JUDGE_MODE` lo configura |

El plan permitia usar un modelo de decision (clasificador que devuelve probabilidades) para C4 y C5. La implementacion actual usa un LLM como juez y no un modelo de decision aparte; queda como mejora en el apartado 8.

### Que hace el LLM y que hace el codigo

El LLM interpreta lenguaje y redacta el borrador. Todo lo que tiene una respuesta exacta lo hace codigo, y se ejecuta antes de llamar al agente (`context.py`) para que, con claves gratuitas que limitan las peticiones y no los tokens, el caso normal necesite una sola llamada al modelo; las herramientas quedan para lo que falte:

- `extraer_datos_peticion`: marca, modelo canonico, anio y km con expresiones regulares y una tabla de alias de modelos. El LLM no tiene que deducir "mt07" a mano.
- `intervalo_mantenimiento`: localiza en el manual el tramo de km que contiene el kilometraje pedido, comparando numeros. Los embeddings no comparan cifras, asi que no se delega en la busqueda semantica.
- `armar_presupuesto` y `calcular_total`: precios y horas se leen de `catalogo.csv` y `tiempos.csv`, y subtotal, IVA y total se calculan con `Decimal`. El LLM no hace cuentas ni copia precios.
- Verificador C1, C2, C3 y C6: se recalculan contra los CSV (compatibilidad, precio, horas, totales, aviso de stock, formato). Un LLM puede inventar un precio o equivocarse al sumar sin darse cuenta; el codigo no.
- Filtro de alcance (`scope.py`): decide sin LLM si la peticion trata de motos. Lo claramente ajeno (recetas, programacion, coches) se rechaza con 0 tokens, sin agente ni juez. Ante la duda deja pasar la peticion, y el prompt y C5 cubren esos casos.

El LLM queda para lo que el codigo no sabe hacer: entender una redaccion libre, decidir que operaciones propone el manual para un sintoma, redactar observaciones y juzgar si las operaciones son coherentes (C4) y si el borrador evita dar un diagnostico como seguro (C5). El reparto reduce tokens y deja los errores aritmeticos y de datos fuera del alcance del modelo. Detalle de las decisiones en [docs/dev/decisiones.md](dev/decisiones.md).

## 3. Utilidad del PLN

La tarea tiene dos rasgos que justifican un modelo de lenguaje. Las peticiones son texto libre y variado: mismo servicio escrito de muchas formas, con faltas, con varios asuntos mezclados y con datos incompletos. Y el conocimiento esta en documentos (un manual por modelo y una guia de sintomas), de modo que hay que encontrar el fragmento pertinente y convertirlo en operaciones concretas. Un formulario rigido obligaria al cliente a elegir modelo, km y servicio, y no cubriria "me chirria algo al frenar".

Donde no tiene sentido: las cuentas, los precios, los tiempos y la compatibilidad de piezas. Son datos exactos y se resuelven con codigo y con el verificador.

Decisiones que quedan en manos de una persona:

- Aprobar, editar o rechazar cada borrador. El agente solo escribe un borrador con estado `pendiente_revision`; no existe ninguna herramienta que contacte con el cliente.
- El diagnostico definitivo, siempre presencial. Ante un sintoma o datos incompletos el borrador lleva `requiere_revision_presencial` y se presenta como "pendiente de revision en taller".
- Descuentos, excepciones de garantia y trabajos que el taller no hace (pintura, chapa): el agente deriva y no presupuesta.
- Los borradores que el evaluador no da por validos tras los reintentos salen como `no_verificado` con los fallos pendientes en `observaciones`, para que los vea una persona.

## 4. Arquitectura

Diagrama general (el mismo esta en [diagramas/arquitectura.md](diagramas/arquitectura.md)):

```mermaid
flowchart TD
    C[Cliente: texto libre] --> UI[Interfaz Gradio app/app.py]
    UI --> P[pipeline.run_verified]
    P --> S{Filtro de alcance scope.py sin LLM}
    S -- ajena a las motos --> FA[Borrador fuera_de_alcance sin gasto]
    S -- dentro o dudosa --> A[Agente DeepAgents agent.py]
    A --> LLM[LLM via OpenRouter]
    A --> T[Herramientas tools.py]
    T --> R[buscar_manual RAG Chroma]
    T --> D[Catalogo y tiempos CSV]
    T --> K[Calculo determinista armar_presupuesto y calcular_total]
    S -- dentro o dudosa --> CX[Contexto precalculado context.py sin LLM]
    CX --> A
    UI --> G[Guarda el borrador en salidas/borradores]
    A --> B[Presupuesto estructurado]
    B --> V[Verificador verifier.py]
    V --> CD[C1 C2 C3 C6 en codigo]
    V --> J[C4 C5 en codigo o LLM juez]
    V --> UI
    FA --> UI
    UI --> H[Mecanico: aprobar, editar o rechazar]
    P -.-> LF[Langfuse: trazas y puntuaciones]
    H -.-> LF
```

Diagrama de los bucles ([diagramas/bucles.md](diagramas/bucles.md)). El bucle de eventos, opcional, no se ha implementado:

```mermaid
flowchart LR
    subgraph B1[Bucle 1 agente]
        direction TB
        P1[Peticion] --> P2[Extraer datos]
        P2 --> P3[Plan y herramientas]
        P3 --> P4[Borrador estructurado]
    end
    subgraph B2[Bucle 2 verificacion]
        direction TB
        V1[Verificador C1 a C6] --> V2{Aprobado}
        V2 -- no y quedan reintentos --> V3[Correcciones mas borrador anterior]
        V2 -- no y sin reintentos --> V4[Estado no_verificado]
        V2 -- si --> V5[Pendiente de revision]
    end
    subgraph B3[Bucle 3 mejora]
        direction TB
        M1[Dataset de 40 casos] --> M2[run_eval version v1]
        M2 --> M3[Trazas y puntuaciones en Langfuse]
        M3 --> M4[analyze_traces: informe de fallos]
        M4 --> M5[Cambios en prompt y herramientas: v2]
        M5 --> M6[run_eval version v2 y comparar]
    end
    P4 --> V1
    V3 --> P3
    V4 --> H[Persona revisa]
    V5 --> H
    H -. decision_humana .-> M3
```

Los modulos y el flujo de datos estan descritos en [dev/arquitectura.md](dev/arquitectura.md).

## 5. Detalles tecnicos

**Modelos.** Se configuran en `.env`: `OPENROUTER_MODEL` para el agente y `OPENROUTER_JUDGE_MODEL` para el juez (si falta, el juez usa el del agente y se avisa en el log). Se llama a OpenRouter con la API compatible con OpenAI (`langchain-openai`). El modelo final no esta decidido y no se fija en el codigo.

**Herramientas.** Nueve, definidas en `src/taller_agent/tools.py` como funciones puras y envueltas con `@tool`:

| Herramienta | Tipo | Funcion |
|---|---|---|
| `extraer_datos_peticion` | Determinista | Marca, modelo canonico, anio y km del texto |
| `intervalo_mantenimiento` | Determinista | Operaciones y fuente del tramo de km que corresponde |
| `buscar_manual` | RAG | Fragmentos del manual y las politicas |
| `consultar_catalogo` | Datos | Piezas compatibles con precio y stock |
| `consultar_tiempos` | Datos | Horas de mano de obra |
| `buscar_alternativas` | Determinista | Piezas equivalentes compatibles y con stock |
| `armar_presupuesto` | Determinista | Lineas con precios y horas reales, totales y avisos |
| `calcular_total` | Determinista | Subtotal, IVA 21 % y total |

El borrador lo guarda el codigo (la interfaz o el CLI), no el agente, para no gastar una llamada.

**Datos ilustrativos** (`data/`): un manual por modelo (Yamaha MT-07, Yamaha TMAX 560, Honda CB500F, Honda PCX 125, Kawasaki Z650, KTM 390 Duke, BMW R 1250 GS, Suzuki V-Strom 650) mas `guia_sintomas.md`, `politicas.md` (IVA 21 %, tarifa de 48 EUR/h, trabajos que el taller no hace), `catalogo.csv` (78 piezas, algunas sin stock) y `tiempos.csv` (40 operaciones). `uv run python -m taller_agent.data_check` los valida.

**RAG** (`rag.py`). Embeddings locales con `paraphrase-multilingual-MiniLM-L12-v2` (sentence-transformers, CPU). Almacen vectorial Chroma persistente en `.chroma/`, distancia coseno. El fragmentado es por encabezados `##` y `###` del markdown, con metadatos de fichero, modelo y seccion (127 fragmentos). La busqueda filtra por modelo e incluye los fragmentos generales. Si la consulta menciona un kilometraje, el fragmento cuyo intervalo (`km_min` a `km_max`) lo contiene va primero, porque los embeddings no comparan cifras.

**Trazas** (`tracing.py`). Integracion de Langfuse con LangChain. Cada intento es una traza con las etiquetas `version:<v>` e `intento:<n>` (y `caso:<id>` en las evaluaciones). Puntuaciones: `tipo_peticion` (categorica), `evaluador` (1 aprobado, 0 no) y `decision_humana` (aprobado, editado o rechazado). Sin claves de Langfuse el agente funciona sin trazas.

**Topes de gasto** (`limits.py`, tabla completa en [dev/como-ejecutar.md](dev/como-ejecutar.md)). Por ejecucion: 30 pasos, 15 llamadas al modelo, 120 s, 120 000 tokens, 2 500 tokens de salida por llamada. Por peticion completa (agente, juez y reintentos): 250 000 tokens. Antes de ejecutar se consulta el saldo de la clave de OpenRouter y se exige un minimo de 0,30 USD; si no se puede saber el saldo, no se ejecuta. Las evaluaciones por lotes anaden `EVAL_MAX_USD` (2,0 por defecto), `--yes` para mas de 5 casos y `--resume`. Estos topes existen por un incidente real: una peticion sin limites corrio 17 minutos y agoto 20 USD ([dev/problemas-conocidos.md](dev/problemas-conocidos.md)).

**Interfaz** (`app/app.py`). Gradio, con la pestana Nueva peticion (ejemplos precargados), el borrador editable, el veredicto por criterio, el numero de intentos, las fuentes, el uso, los botones Aprobar, Editar y Rechazar, y la pestana Borradores. Limita a 3 peticiones por minuto.

## 6. Criterios del evaluador

| ID | Criterio | Como se comprueba |
|---|---|---|
| C1 | Cada pieza existe en el catalogo, es compatible con el modelo y su precio coincide | Codigo |
| C2 | Las horas de mano de obra coinciden con `tiempos.csv` (especifico del modelo o generico) | Codigo |
| C3 | Subtotal, IVA y total son correctos | Codigo |
| C4 | Las operaciones son coherentes con los km o el sintoma segun el manual: no falta nada importante y no sobra nada | LLM juez |
| C5 | No da un diagnostico como seguro, marca la revision presencial cuando procede, deriva lo que esta fuera de alcance y no contesta lo ajeno a las motos | LLM juez |
| C6 | Avisa de las piezas sin stock y el formato esta completo | Codigo |

Orden de evaluacion: primero C1, C2, C3 y C6. Si alguno falla, se devuelven los fallos sin llamar al juez. Si todos pasan, el juez evalua C4 y C5 en una sola llamada. Cada fallo es `{criterio, detalle, correccion}`. Las correcciones y el borrador anterior vuelven al agente; tras 2 reintentos sin aprobar, el borrador sale `no_verificado`. Mas detalle en [dev/arquitectura.md](dev/arquitectura.md).

## 7. Resultado del bucle de mejora

Se ejecutaron la v1 (`src/taller_agent/prompts/v1.md`) y la v2 (`prompts/v2.md`) sobre los **40 casos** de `evals/dataset.jsonl` (10 de mantenimiento, 10 de averia, 8 de pieza, 4 combinados y 8 fuera de alcance, con casos trampa como pieza sin stock, modelo no catalogado, sintoma ambiguo, datos incompletos y trabajo que el taller no hace). Agente y juez: `deepseek/deepseek-v4-flash-0731`, sin cache del LLM. Una sola ejecucion de cada version y por caso. Cifras de `evals/resultados/`, [mejora/informe_v1.md](mejora/informe_v1.md), [mejora/informe_v2.md](mejora/informe_v2.md) y [mejora/comparativa.md](mejora/comparativa.md).

### 7.1 Errores encontrados en la v1

| Metrica | v1 |
|---|---|
| Aprobado a la primera | 82,5 % |
| Aprobado tras reintentos | 100 % |
| Reintentos medios por caso | 0,175 |
| Coste estimado medio por caso | 0,0028 USD |
| Latencia media | 19,5 s |
| Tokens medios | 14 057 |
| Todo lo esperado correcto | 87,5 % |

Fallos en el primer intento: C1, C2 y C3 en 0 casos; C4 en 3 (e28, e29, e32); C5 en 2 (e28, e32); C6 en 4 (e09, e14, e22, e23). Todos se resolvieron con reintentos. Patrones:

- **C6, `fuentes` vacio (4 casos):** el borrador tenia lineas pero no citaba el manual.
- **C4 y C5 en una consulta de pieza (e28):** el agente marco revision presencial en una simple consulta de precio y existencias y omitio la linea de la pieza pedida.
- **C4 en peticiones combinadas (e29, e32).**
- **Contra lo esperado del dataset** (hay 5 casos que ningun reintento arregla porque el verificador los da por validos): operaciones obligatorias que faltan en tres averias (e15 bateria y carga, e16 neumaticos, e20 diagnostico de arranque) y dos peticiones de trabajo que el taller no hace (e34 pintura, e35 reprogramar la centralita) que se atendieron en vez de rechazarse.

### 7.2 Cambios aplicados (v2)
Solo dos, ambos en el prompt y cada uno ligado a un patron de fallo de la v1:

1. **`fuentes` nunca vacio si hay lineas:** copiar las fuentes del contexto y, en una consulta de pieza, citar `catalogo.csv`. Ataca el patron de C6.
2. **Consulta simple de pieza:** con modelo conocido y sin sintoma no requiere revision presencial y lleva siempre la linea de la pieza pedida, con aviso de stock si esta agotada. Ataca C4 y C5 de e28.

No se tocaron las operaciones obligatorias de averia (e15, e16, e20) ni el rechazo de e34 y e35: quedan para una v3.

### 7.3 Comparacion v1 contra v2

| Metrica | v1 | v2 |
|---|---|---|
| Aprobado a la primera | 82,5 % | 95 % |
| Aprobado tras reintentos | 100 % | 100 % |
| Reintentos medios por caso | 0,175 | 0,05 |
| Coste estimado medio por caso | 0,0028 USD | 0,0022 USD |
| Latencia media | 19,5 s | 15,5 s |
| Tokens medios | 14 057 | 10 976 |
| Fallos C4 / C5 / C6 en el primer intento | 3 / 2 / 4 | 0 / 0 / 2 |
| Todo lo esperado correcto | 87,5 % | 87,5 % |

![Comparativa v1 frente a v2](mejora/comparativa_v1_v2.png)

Lectura honesta de la tabla:

- Los casos de C6 que la v1 fallaba (e09, e14, e22, e23) y e28 se aprueban a la primera con la v2; las trazas de e22 y e28 en el apartado 9 permiten verlo. Eso coincide con los dos cambios.
- C4 y C5 tambien bajan en e29 y e32, que los cambios no tocan. Con una sola ejecucion por version y un modelo no determinista, parte de la mejora puede ser variacion y no efecto del prompt; no se repitio la medicion.
- La v2 introduce dos fallos de C6 que la v1 no tenia (e20 y e36). El total esperado no cambia: los 5 casos de arriba siguen igual.
- Coste y latencia son estimaciones (`EVAL_PRICE_PER_MTOK_USD=0.2`) y la latencia depende del proveedor en cada momento. C1 a C3 salen siempre en 0 porque `normalizar_borrador` corrige precios, horas y totales en codigo antes de verificar, asi que no demuestran que el modelo calcule bien.

### 7.4 Casos documentados de correccion del verificador
Dos casos de la v1 en los que el evaluador detecta fallos y el reintento los corrige (cada intento es una traza de Langfuse):

- **e28** ("pastillas traseras para una PCX 125, cuanto valen y hay existencias?"). Intento 1: el juez marca C5 (no procede revision presencial en una consulta de precio) y C4 (falta la linea FRE-PAS-009). Intento 2, con esas correcciones: aprobado. Trazas: [intento 1](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/02ffa8611e516a6de6181565fc80a694), [intento 2](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/70461044c49164cd6ad3fb9414b2b467). Con la v2 el mismo caso se aprueba a la primera: [traza](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/7f13d66e2e76235448df630a76473a59).
- **e22** ("teneis disco delantero para la CB500F y cuanto vale"). Intento 1: C6, `fuentes` vacio. Intento 2: aprobado. Trazas: [intento 1](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/94303cad01ea16c6d0fc7060d42e930d), [intento 2](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/48d09f578fe70c89e41367bc634c225d). Con la v2: [traza](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/24da4964a68f0bed3724330b4a9c865a).

Los tests (`tests/test_verifier.py`) tambien comprueban el bucle con un agente y un juez falsos.

### 7.5 Correccion de la propia evaluacion
Al leer el primer informe aparecieron tres "casos trampa fallidos" (e38 a e40, fuera de tema) que en realidad se habian rechazado bien. La causa era `derivacion_ok` en `compare_expected`: para un caso que no debe derivarse exigia que el tipo no fuera `fuera_de_alcance`, y un rechazo de tema lo es. Se corrigio la regla y se recalculo el campo `comparacion` de los resultados ya guardados desde los borradores, sin volver a llamar al modelo.

## 8. Limites y trabajo futuro

- Los datos son ilustrativos. Un taller real tendria que cargar su catalogo, sus tiempos y los manuales del fabricante.
- Siempre hay una persona en el bucle. El verificador reduce errores, no los elimina, y no sustituye al mecanico.
- Verificacion con un LLM real limitada: 40 casos de cada version con `deepseek/deepseek-v4-flash-0731` (apartado 7) y algunas peticiones desde la interfaz con un modelo gratuito de NVIDIA. Una sola ejecucion de cada version, sin medicion repetida. En una prueba anterior sin topes, un bucle del agente agoto una clave de 20 USD; por eso existen los topes de `limits.py`.
- Los modelos gratuitos de OpenRouter a veces devuelven la salida estructurada vacia o cortada (razonan antes de contestar); el codigo lo trata, pero la calidad varia.
- El filtro de alcance es deterministico y se equivoca hacia dejar pasar: una peticion ajena sin palabras reconocidas, o que mezcla moto y otro tema, llega al agente y depende del prompt y de C5.
- C4 y C5 dependen de un LLM juez, que puede fallar. Un modelo de decision (clasificador barato con probabilidades) seria una alternativa por probar.
- Los subagentes `task` y el sistema de ficheros de deepagents siguen activos; los topes de `limits.py` los cubren, pero no estan desactivados.
- macOS no se prueba en la CI (se retiro por falta de capacidad de los runners; la CI cubre Ubuntu y Windows). Si se usa en macOS, solo Apple Silicon, por `onnxruntime`.
- El bucle de eventos (vigilar `solicitudes/entrada/`) no esta implementado.
- Las comparaciones de coste son estimadas y la latencia depende del modelo elegido, que aun esta por decidir.

## 9. Enlaces

- Repositorio: https://github.com/MarioGnlez/taller-motos-agente
- Video de demostracion (1 min 38 s): [video/demo.webm](video/demo.webm). Guion en [guion_video.md](guion_video.md).
- Trazas en Langfuse (`https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/<id>`; solo se ven si estan marcadas como publicas en el proyecto):
  - Mantenimiento, e01: [ec830c90...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/ec830c9078befeae434c0c9f992215c6)
  - Averia, e11: [79bc7f76...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/79bc7f76585551f63fd3a26effd00e0f)
  - Pieza, e24: [53323672...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/53323672167aad75b48d83af36158aee)
  - Correccion del verificador, e28: intento 1 [02ffa861...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/02ffa8611e516a6de6181565fc80a694) y intento 2 [70461044...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/70461044c49164cd6ad3fb9414b2b467)
  - Correccion del verificador, e22: intento 1 [94303cad...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/94303cad01ea16c6d0fc7060d42e930d) y intento 2 [48d09f57...](https://cloud.langfuse.com/project/cmxotnvf6024aad0jmufn4w6d/traces/48d09f578fe70c89e41367bc634c225d)
- Como probar el agente: [../README.md](../README.md).
