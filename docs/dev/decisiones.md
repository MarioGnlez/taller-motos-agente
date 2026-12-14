# Decisiones

| Fecha | Decision | Alternativas | Motivo |
|---|---|---|---|
| 2026-12-14 | Codigo en ingles, textos y documentacion en castellano | Todo en castellano | Recomendacion del plan (0.3) |
| 2026-12-14 | hatchling como backend de build, layout `src/` | setuptools | Ligero y sin configuracion extra |
| 2026-12-14 | pre-commit con hooks locales que llaman a `uv run` | Repos remotos de ruff | Una sola version de ruff, la del lockfile |
| 2026-12-14 | Validador de datos como modulo `taller_agent.data_check` con test | Script suelto en scripts/ | Se ejecuta igual en los tres sistemas y la CI lo comprueba |
| 2026-12-14 | Embeddings con paraphrase-multilingual-MiniLM-L12-v2 y Chroma en `.chroma/` con distancia coseno | Otros modelos mas grandes; FAISS | Multilingue, ligero y corre en CPU |
| 2026-12-14 | `search()` extrae km_min/km_max de los fragmentos y prioriza el intervalo que contiene el kilometraje de la consulta | Solo similitud semantica | Los embeddings no comparan cifras y "20000 km" no encontraba el intervalo de 18000 km |
| 2026-12-14 | macOS soportado solo en Apple Silicon (arm64) | Intel | `onnxruntime`, dependencia de Chroma, no publica ruedas para macOS Intel |
| 2026-12-14 | Importe de linea = cantidad * precio + horas * 48, redondeado a 2 decimales antes de sumar | Redondear solo el total | Los totales cuadran con lo que se ve en cada linea |
| 2026-12-14 | Tipo de peticion como puntuacion categorica en Langfuse, version e intento como etiquetas y atributo `version` | Etiqueta de tipo al inicio | El tipo solo se conoce tras la ejecucion y las etiquetas se fijan antes |
| 2026-12-14 | Peticion de Mario: el agente rechaza lo que no sea de motos del taller y se anaden herramientas deterministas para tareas mecanicas | Dejarlo todo al LLM | Menos tokens, resultados fiables y limite de uso claro. Detalle en progreso.md |
