# Decisiones

| Fecha | Decision | Alternativas | Motivo |
|---|---|---|---|
| 2026-12-14 | Codigo en ingles, textos y documentacion en castellano | Todo en castellano | Recomendacion del plan (0.3) |
| 2026-12-14 | hatchling como backend de build, layout `src/` | setuptools | Ligero y sin configuracion extra |
| 2026-12-14 | pre-commit con hooks locales que llaman a `uv run` | Repos remotos de ruff | Una sola version de ruff, la del lockfile |
| 2026-12-14 | Validador de datos como modulo `taller_agent.data_check` con test | Script suelto en scripts/ | Se ejecuta igual en los tres sistemas y la CI lo comprueba |
| 2026-12-14 | Se quita macOS de la CI por decision de Mario; la CI cubre ubuntu y windows | Mantener macOS | Los runners macOS de GitHub llevaban horas sin capacidad y bloqueaban cada PR. El codigo sigue sin rutas ni scripts especificos de sistema, pero macOS ya no se verifica |

