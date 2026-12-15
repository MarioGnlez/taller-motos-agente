# Informe de la version v1

Casos analizados: 25.

## Resultado global

| Metrica | Valor |
|---|---|
| Aprobado a la primera | 80 % |
| Aprobado tras reintentos | 100 % |
| Reintentos medios por caso | 0.2 |
| Coste medio por caso | 0.0025 USD |
| Latencia media | 14.298 s |
| Tokens medios | 12459.2 |

## Fallos por criterio

Casos con algun fallo en el criterio, en el primer intento y al final.

| Criterio | Descripcion | Primer intento | Sin resolver |
|---|---|---|---|
| C1 | Piezas: existen, son compatibles y el precio coincide | 0 | 0 |
| C2 | Horas de mano de obra segun tiempos.csv | 0 | 0 |
| C3 | Subtotal, IVA y total | 0 | 0 |
| C4 | Operaciones coherentes con los km o el sintoma | 1 | 0 |
| C5 | Sin diagnostico seguro, revision presencial y alcance | 1 | 0 |
| C6 | Aviso de stock y formato completo | 4 | 0 |

## Patrones

- Por criterio: `C6`, 4 casos. Ejemplos: e09 (traza b433801d8b60010ef7c6e8f67762651b), e14 (traza fad93ba02b09baecfa2c4e4c47426efb), e22 (traza 94303cad01ea16c6d0fc7060d42e930d).
- Por criterio: `C4`, 1 casos. Ejemplos: e28 (traza 02ffa8611e516a6de6181565fc80a694).
- Por criterio: `C5`, 1 casos. Ejemplos: e28 (traza 02ffa8611e516a6de6181565fc80a694).
- Por criterio y tipo de peticion: `C6 en peticiones de tipo pieza`, 2 casos. Ejemplos: e22 (traza 94303cad01ea16c6d0fc7060d42e930d), e23 (traza 04b6ca3c6aabc4ac8df3bd871b8d4a95).
- Casos trampa que fallan: `pieza_sin_stock`, 2 casos. Ejemplos: e22 (traza 94303cad01ea16c6d0fc7060d42e930d), e28 (traza 02ffa8611e516a6de6181565fc80a694).

## Comparacion con lo esperado

| Comprobacion | Casos correctos |
|---|---|
| Operaciones obligatorias presentes | 100 % |
| Derivacion correcta | 100 % |
| Rechazo de tema correcto | 100 % |
| Aviso de stock | 100 % |
| Todo correcto | 100 % |

## Casos no aprobados al final

Ninguno.

## Causas probables

- C4 (1 casos): Operaciones que faltan o sobran respecto al manual. Revisar el fragmentado del RAG y que se use `intervalo_mantenimiento` en las revisiones por km.
- C5 (1 casos): Diagnostico presentado como seguro, revision presencial sin marcar o tema ajeno atendido. Reforzar esas reglas en el prompt y el filtro de alcance.
- C6 (4 casos): Piezas sin stock sin avisar o formato incompleto. Revisar que las observaciones de `armar_presupuesto` lleguen al borrador final.
- El caso trampa `pieza_sin_stock` falla en 2 casos: el prompt no cubre bien esa situacion.
- C6 en peticiones de tipo pieza: 2 casos, un tipo de peticion concentra el fallo.

## Langfuse

Trazas de la version en Langfuse: 43, con puntuacion `evaluador`: 38. Trazas de los resultados locales presentes en Langfuse: 27 de 27.
