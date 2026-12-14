# Taller Motos Bahia: agente de presupuestos

Agente que prepara borradores de presupuesto para un taller de motos ficticio a partir de peticiones en texto libre. Una persona revisa cada borrador; el agente nunca envia nada al cliente.

Los precios, referencias, tiempos e intervalos de los datos son ilustrativos y no proceden de ningun fabricante.

## Requisitos
Python 3.12 y [uv](https://docs.astral.sh/uv/).

## Instalacion
```
uv sync
cp .env.example .env
```
Rellena en `.env` las claves de OpenRouter y Langfuse.

## Desarrollo
```
uv run pytest
uv run ruff check .
```

El resto del README (uso, estructura y limitaciones) se completa en la fase 8.
