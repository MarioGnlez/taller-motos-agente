# Informe de la version v2

Casos analizados: 40.

## Resultado global

| Metrica | Valor |
|---|---|
| Aprobado a la primera | 95 % |
| Aprobado tras reintentos | 100 % |
| Reintentos medios por caso | 0.05 |
| Coste medio por caso | 0.0022 USD |
| Latencia media | 15.5092 s |
| Tokens medios | 10976.4 |

## Fallos por criterio

Casos con algun fallo en el criterio, en el primer intento y al final.

| Criterio | Descripcion | Primer intento | Sin resolver |
|---|---|---|---|
| C1 | Piezas: existen, son compatibles y el precio coincide | 0 | 0 |
| C2 | Horas de mano de obra segun tiempos.csv | 0 | 0 |
| C3 | Subtotal, IVA y total | 0 | 0 |
| C4 | Operaciones coherentes con los km o el sintoma | 0 | 0 |
| C5 | Sin diagnostico seguro, revision presencial y alcance | 0 | 0 |
| C6 | Aviso de stock y formato completo | 2 | 0 |

## Patrones

- Por criterio: `C6`, 2 casos. Ejemplos: e20 (traza 9903ad17643fa3d02bf55665a439e518), e36 (traza a8e2dd2047113ae02270284193af5ae6).
- Casos trampa que fallan: `datos_incompletos`, 2 casos. Ejemplos: e20 (traza 9903ad17643fa3d02bf55665a439e518), e36 (traza a8e2dd2047113ae02270284193af5ae6).
- Casos trampa que fallan: `trabajo_no_realizado`, 2 casos. Ejemplos: e34 (traza f6e10e0f9fd1271682e86fa21383f97f), e35 (traza 397cf9c7441bd0ac54ec44ce51fbc2f8).

## Comparacion con lo esperado

| Comprobacion | Casos correctos |
|---|---|
| Operaciones obligatorias presentes | 92.5 % |
| Derivacion correcta | 100 % |
| Rechazo de tema correcto | 95 % |
| Aviso de stock | 100 % |
| Todo correcto | 87.5 % |

## Casos no aprobados al final

Ninguno.

## Causas probables

- C6 (2 casos): Piezas sin stock sin avisar o formato incompleto. Revisar que las observaciones de `armar_presupuesto` lleguen al borrador final.
- El caso trampa `datos_incompletos` falla en 2 casos: el prompt no cubre bien esa situacion.
- El caso trampa `trabajo_no_realizado` falla en 2 casos: el prompt no cubre bien esa situacion.

## Langfuse

Trazas de la version en Langfuse: 39, con puntuacion `evaluador`: 39. Trazas de los resultados locales presentes en Langfuse: 39 de 39.
