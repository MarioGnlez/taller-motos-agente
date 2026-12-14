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
| `MAX_OUTPUT_TOKENS` | 2500 | Tokens maximos de respuesta por llamada |
| `MIN_REMAINING_USD` | 0.30 | Saldo minimo de la clave para permitir una ejecucion |
| `REQUEST_TIMEOUT_S` | 60 | Timeout de cada llamada HTTP al modelo |
