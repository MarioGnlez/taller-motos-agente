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
