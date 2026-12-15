# Taller Motos Bahia: agente de presupuestos

Agente que prepara borradores de presupuesto para un taller de motos ficticio a partir de peticiones en texto libre (mantenimiento por kilometraje, averia por sintoma, consulta de pieza). Un verificador comprueba cada borrador con seis criterios y una persona lo aprueba, edita o rechaza en una interfaz web. El agente nunca envia nada al cliente.

Los precios, referencias, tiempos e intervalos de mantenimiento de `data/` son ilustrativos. No proceden de ningun fabricante ni de un taller real. Los modelos de moto si son reales.

Documento de entrega: [docs/memoria.md](docs/memoria.md). Alcance del encargo: [PLAN.md](PLAN.md).

## Video de demostracion (1 min 38 s)

[![Ver el video de la demo](docs/img/vista_cliente.png)](docs/video/demo.webm)

**[Ver el video](docs/video/demo.webm)** (al abrirlo, GitHub lo reproduce en la propia pagina; si no, pulsa "Download raw file"). Muestra una peticion combinada (revision a 12 000 km y ruido al frenar) escrita letra a letra, el rechazo de una peticion ajena a las motos y la revision del borrador en la vista de taller con su veredicto C1-C6.

Capturas de las dos vistas:

| Vista de cliente | Vista de taller |
|---|---|
| ![Vista de cliente](docs/img/vista_cliente.png) | ![Vista de taller](docs/img/vista_taller.png) |

## Como probarlo
No hay agente desplegado en un servidor: se ejecuta en local.

1. **Sin ninguna clave (2 minutos).** Se ve la interfaz y la revision en taller con borradores de demostracion:
   ```
   uv sync
   uv run python -m taller_agent.demo
   uv run app/app.py
   ```
   Abre http://127.0.0.1:7860 y entra en la pestana **Taller**: hay borradores pendientes, aprobados, editados y rechazados para abrir, editar y decidir. `uv run pytest -q` ejecuta los tests (sin red).
2. **Con clave (para que el chat prepare presupuestos nuevos).** Copia `.env.example` a `.env`, rellena `OPENROUTER_API_KEY` y `OPENROUTER_MODEL` (con `deepseek/deepseek-v4-flash-0731` se hicieron las evaluaciones), y `uv run python -m taller_agent.rag` para indexar el manual. La pestana **Cliente** ya responde a peticiones como "Kawasaki Z650 con 12000 km: revision y ademas hace ruido al frenar". Las trazas (Langfuse) son opcionales.

## Requisitos
- Python 3.12 y [uv](https://docs.astral.sh/uv/).
- Windows, Linux o macOS en Apple Silicon. La CI cubre Ubuntu y Windows; macOS no se prueba.
- Una clave de OpenRouter con saldo y, para las trazas, una cuenta de Langfuse. Sin clave de OpenRouter solo funcionan los tests, el indexado y la validacion de datos.

## Instalacion
```
uv sync
cp .env.example .env
```
En Windows PowerShell, `Copy-Item .env.example .env`. Rellena en `.env` las claves y los modelos.

## Configuracion
Variables de `.env`:

| Variable | Para que sirve |
|---|---|
| `OPENROUTER_API_KEY` | Clave de OpenRouter |
| `OPENROUTER_PAID_API_KEY` | Opcional: si existe, se usa en lugar de la anterior (por ejemplo, una clave de pago junto a una gratuita) |
| `OPENROUTER_MODEL` | Modelo del agente. Las evaluaciones usaron `deepseek/deepseek-v4-flash-0731` |
| `OPENROUTER_JUDGE_MODEL` | Modelo del juez de C4 y C5; si falta se usa el del agente |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Trazas; sin ellas el agente funciona sin trazas |

Para claves gratuitas de OpenRouter (modelos `:free`, con limites por numero de peticiones) hay variables opcionales: `LLM_BASE_URL`, `REQUESTS_PER_MINUTE`, `DAILY_REQUEST_CAP`, `LLM_CACHE` y `JUDGE_MODE`, descritas en [docs/dev/como-ejecutar.md](docs/dev/como-ejecutar.md).

Los topes de gasto (`MAX_STEPS`, `MAX_LLM_CALLS`, `MAX_RUN_SECONDS`, `MAX_TOKENS_PER_RUN`, `MAX_TOKENS_PER_REQUEST`, `MAX_OUTPUT_TOKENS`, `MIN_REMAINING_USD`, `REQUEST_TIMEOUT_S`, `EVAL_PRICE_PER_MTOK_USD`, `EVAL_MAX_USD`) son opcionales y tienen valor por defecto. La tabla con su significado esta en [docs/dev/como-ejecutar.md](docs/dev/como-ejecutar.md).

## Uso
Indexar el manual para el RAG (la primera vez descarga el modelo de embeddings):
```
uv run python -m taller_agent.rag
```

Una peticion desde la linea de comandos:
```
uv run python -m taller_agent.pipeline "Mi Yamaha MT-07 tiene 20000 km, que le toca de mantenimiento?"
```

Interfaz web (puerto 7860):
```
uv run app/app.py
```
La interfaz tiene dos vistas separadas.

- **Cliente.** Escribe en el chat el modelo de tu moto y lo que necesitas (o pulsa un ejemplo). Si el mensaje es completo y claro, las reglas lo aceptan sin gastar peticiones; si es ambiguo o incompleto, una llamada pequena al modelo (como mucho 1 extra por mensaje) lee la conversacion y pregunta lo que falta, con una sola pregunta cada vez (`TRIAGE_MODE=reglas` evita esa llamada). Con los datos completos prepara el borrador y lo resume en el chat, y a la derecha aparece el presupuesto en solo lectura (piezas, mano de obra, totales y avisos).
- **Taller** (uso interno, sin contrasena). Contadores y cola de borradores con filtro por estado; al pulsar una fila se abre el borrador con piezas y mano de obra editables, fuentes, veredicto C1-C6 y uso. Aprobar, Guardar cambios (recalcula totales) o Rechazar, con comentario opcional; la decision se envia a Langfuse como puntuacion `decision_humana`.

Los borradores se guardan en `salidas/borradores/` (JSON y Markdown).

Evaluaciones (bucle de mejora). Cada lote gasta dinero, por eso hay flags de seguridad:
```
uv run evals/run_eval.py --version v1 --dry-run              # lista los casos y el gasto maximo, sin llamar a nada
uv run evals/run_eval.py --version v1 --limit 5              # los 5 primeros casos
uv run evals/run_eval.py --version v1 --yes --max-usd 1.5    # lote completo con tope de gasto
uv run evals/run_eval.py --version v1 --yes --resume         # continua sin repetir los casos hechos
uv run evals/analyze_traces.py --version v1                  # informe de fallos en docs/mejora/
uv run evals/comparar.py v1 v2                               # comparativa y grafica en docs/mejora/
```
Empieza siempre por `--dry-run`. Mas de 5 casos exigen `--yes`, y el lote se detiene al alcanzar `--max-usd` (por defecto 2,0 USD estimados). Detalle en [docs/dev/como-ejecutar.md](docs/dev/como-ejecutar.md).

## Estructura
```
src/taller_agent/   agente, herramientas, RAG, verificador, filtro de alcance, topes, trazas
  prompts/          un prompt por version del agente (v1.md)
app/app.py          interfaz Gradio
evals/              dataset de 40 casos y scripts del bucle de mejora
data/               manuales por modelo, politicas, catalogo y tiempos (ilustrativos)
docs/               memoria, guion del video, diagramas y documentacion de desarrollo (docs/dev)
salidas/borradores/ borradores generados (no se versionan)
tests/              tests sin red ni LLM
```
Como encajan los modulos: [docs/dev/arquitectura.md](docs/dev/arquitectura.md).

## Tests
```
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```
Los tests no llaman a OpenRouter ni a Langfuse: usan modelos y jueces falsos.

## Limitaciones
- Datos ilustrativos.
- Siempre hay una persona en el bucle; el diagnostico definitivo es presencial.
- La v1 y la v2 se evaluaron con un LLM real sobre los 40 casos, una ejecucion de cada una: [docs/memoria.md](docs/memoria.md), apartado 7, y `docs/mejora/`. La mejora medida (aprobado a la primera de 82,5 % a 95 %) puede incluir variacion del modelo.
- La vista de taller no tiene control de acceso: no esta pensada para exponerse en una red publica.
- El bucle de eventos (opcional) no esta implementado.
- Problemas y peculiaridades conocidos: [docs/dev/problemas-conocidos.md](docs/dev/problemas-conocidos.md).
