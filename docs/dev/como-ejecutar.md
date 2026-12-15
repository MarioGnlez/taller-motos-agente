# Como ejecutar

```
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Validar los datos del taller:

```
uv run python -m taller_agent.data_check
```

Construir el indice del RAG (la primera vez descarga el modelo de embeddings):

```
uv run python -m taller_agent.rag
```

Copia `.env.example` a `.env` y rellena las claves antes de usar el agente.

## Topes de una ejecucion

Cada peticion al agente tiene varios topes independientes (`src/taller_agent/limits.py`). Todos se pueden cambiar en `.env` con el nombre indicado. Al alcanzar uno se lanza `BudgetExceeded` y el CLI muestra el error en castellano. Antes de empezar se consulta el saldo de la clave (gratis) y, si no se puede saber, no se ejecuta.

| Variable | Defecto | Para que sirve |
|---|---|---|
| `MAX_STEPS` | 30 | `recursion_limit` de LangGraph (deepagents usa 9999 si no se indica) |
| `MAX_LLM_CALLS` | 15 | Llamadas al modelo por ejecucion, subagentes incluidos |
| `MAX_RUN_SECONDS` | 120 | Tiempo total, comprobado antes de cada llamada al modelo y a cada herramienta |
| `MAX_TOKENS_PER_RUN` | 120000 | Tokens acumulados de entrada y salida |
| `MAX_TOKENS_PER_REQUEST` | 250000 | Tokens de la peticion completa: agente, juez y reintentos |
| `MAX_OUTPUT_TOKENS` | 8000 | Tokens maximos de respuesta por llamada |
| `MIN_REMAINING_USD` | 0.30 | Saldo minimo de la clave para permitir una ejecucion |
| `REQUEST_TIMEOUT_S` | 60 | Timeout de cada llamada HTTP al modelo |

## Claves gratuitas: limites por numero de peticiones

Los modelos `:free` de OpenRouter limitan las peticiones (del orden de 20 por minuto y un tope diario bajo), no los tokens. El objetivo es gastar el minimo de llamadas al modelo por peticion de cliente: una del agente en el camino normal y ninguna o una del juez. Variables opcionales:

| Variable | Defecto | Efecto |
|---|---|---|
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` | Servidor compatible con OpenAI. La comprobacion de saldo solo se hace si es OpenRouter |
| `REQUESTS_PER_MINUTE` | 12 | Cubo de fichas: espera en vez de fallar |
| `DAILY_REQUEST_CAP` | 40 | Tope diario de peticiones reales (agente y juez); al alcanzarlo se lanza `BudgetExceeded` antes de llamar. Contador en `.cache/uso_diario.json`, se reinicia a las 00:00 UTC |
| `LLM_CACHE` | true | Cache en disco de respuestas (`.cache/llm_cache.sqlite`). Un acierto no llama al modelo ni cuenta en el contador diario; se registra en el log y las trazas de Langfuse se siguen creando |
| `TRIAGE_MODE` | auto | Triaje del chat. `auto`: reglas en lo evidente y una llamada pequena al modelo (max. 400 tokens, 1 reintento de 429) en lo ambiguo o incompleto; `siempre`: modelo en todo salvo lo ajeno claro; `reglas`: nunca llama al modelo |
| `TRIAGE_MODEL` | el del agente | Modelo del triaje (opcional) |
| `JUDGE_MODE` | auto | `auto`: C4 y C5 en codigo si el caso es claro y juez LLM si hay duda; `siempre`: juez siempre; `nunca`: sin juez (C4 y C5 quedan "no evaluado" en los casos dudosos) |
| `CACHE_DIR` | `.cache` | Carpeta de la cache y del contador |

Un 429 por minuto se reintenta como mucho 2 veces, esperando `Retry-After` o un retroceso exponencial; un 429 diario agotado para la ejecucion con un mensaje claro. El saldo se consulta como mucho cada 5 minutos y una clave sin limite de gasto (`limit_remaining` null) se permite. Para repetir una ejecucion sin gastar, deja `LLM_CACHE=true`; para medir de verdad, ponlo a `false` o borra `.cache/llm_cache.sqlite`.

`run_eval.py --dry-run` muestra las peticiones estimadas al LLM frente al tope diario y lo que queda hoy. Los casos fuera de alcance no gastan, van primero, y el resto se ordena de menos a mas peticiones; si el tope diario corta el lote, `--resume` lo continua al dia siguiente.

## Bucle de mejora (evals)

La logica esta en `src/taller_agent/evals.py`; los scripts de `evals/` solo son la entrada. Los casos salen de `evals/dataset.jsonl` y los resultados se guardan en `evals/resultados/<version>/<id>.json` (mas `resumen.json`).

```
uv run evals/run_eval.py --version v1 --dry-run             # lista los casos y el gasto maximo, sin llamar a nada
uv run evals/run_eval.py --version v1 --ids e01,e02         # casos concretos
uv run evals/run_eval.py --version v1 --limit 5             # los 5 primeros
uv run evals/run_eval.py --version v1 --yes --max-usd 1.5   # lote completo con tope de gasto
uv run evals/run_eval.py --version v1 --yes --resume        # continua sin repetir los casos con resultado
uv run evals/analyze_traces.py --version v1                 # docs/mejora/informe_v1.md
uv run evals/analyze_traces.py --version v1 --con-llm       # ademas, un resumen con el modelo juez (gasta)
uv run evals/comparar.py v1 v2                              # docs/mejora/comparativa.md y su grafica PNG
```

Topes del lote, ademas de los de una ejecucion:

| Variable o flag | Defecto | Efecto |
|---|---|---|
| `EVAL_MAX_USD` / `--max-usd` | 2.0 | El lote se detiene al alcanzar este gasto estimado. Puede pasarse por, como mucho, un caso |
| `EVAL_PRICE_PER_MTOK_USD` | 3.0 | Precio mezclado de entrada y salida por millon de tokens, con el que se estima el coste. Ajustalo al modelo real |
| `--yes` | no | Obligatorio para ejecutar mas de 5 casos. Antes se imprime el numero de casos y el gasto maximo estimado |
| `--resume` | no | Salta los casos que ya tienen resultado |
| `--dry-run` | no | No llama al modelo, a OpenRouter ni a Langfuse |

El saldo de la clave se comprueba al empezar y cada 10 casos con coste. `BudgetExceeded`, un error de API o de configuracion detienen el lote entero; el caso que fallo no se guarda y `--resume` lo reintenta. Los casos fuera de alcance se resuelven en el filtro previo sin gasto. `analyze_traces.py` lee Langfuse si hay claves (trazas de la version y puntuacion `evaluador`) y, si no, usa solo los resultados locales; sin ninguno de los dos, el informe lo dice. `comparar.py` falla si falta alguna de las dos versiones y solo compara los casos presentes en ambas.

Borradores sinteticos para ver la interfaz sin gastar peticiones al modelo (sustituye solo los marcados como demo):

```
uv run python -m taller_agent.demo
```

## Continuar en otro equipo
Lo que no esta en git: `.env` (claves), `.cache/` (cache del LLM y contador diario), `.chroma/` (indice), `salidas/` (borradores y video).

1. `git clone` del repositorio privado (o `git pull`) y `git checkout feat/evaluacion-v1-v2` si el PR aun no esta fusionado. `uv sync`.
2. Copia `.env.example` a `.env` y rellena las claves de OpenRouter y Langfuse. Para las evaluaciones: `OPENROUTER_MODEL` y `OPENROUTER_JUDGE_MODEL` en `deepseek/deepseek-v4-flash-0731`, y `DAILY_REQUEST_CAP=300` (con modelos de pago el tope de 40 corta el lote).
3. Indice del manual: `uv run python -m taller_agent.rag`. Borradores de demostracion: `uv run python -m taller_agent.demo`. Web: `uv run app/app.py`.
4. Evaluaciones: `uv run python evals/run_eval.py --version v1 --resume --yes` salta los casos que ya tienen resultado en `evals/resultados/v1/`. Con `LLM_CACHE=false` para no reutilizar respuestas.
5. Estado exacto del trabajo en [progreso.md](progreso.md).
