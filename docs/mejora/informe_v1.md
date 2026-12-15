# Informe de la version v1

Casos analizados: 40.

## Resultado global

| Metrica | Valor |
|---|---|
| Aprobado a la primera | 82.5 % |
| Aprobado tras reintentos | 100 % |
| Reintentos medios por caso | 0.175 |
| Coste medio por caso | 0.0028 USD |
| Latencia media | 19.472 s |
| Tokens medios | 14057.2 |

## Fallos por criterio

Casos con algun fallo en el criterio, en el primer intento y al final.

| Criterio | Descripcion | Primer intento | Sin resolver |
|---|---|---|---|
| C1 | Piezas: existen, son compatibles y el precio coincide | 0 | 0 |
| C2 | Horas de mano de obra segun tiempos.csv | 0 | 0 |
| C3 | Subtotal, IVA y total | 0 | 0 |
| C4 | Operaciones coherentes con los km o el sintoma | 3 | 0 |
| C5 | Sin diagnostico seguro, revision presencial y alcance | 2 | 0 |
| C6 | Aviso de stock y formato completo | 4 | 0 |

## Patrones

- Por criterio: `C6`, 4 casos. Ejemplos: e09 (traza b433801d8b60010ef7c6e8f67762651b), e14 (traza fad93ba02b09baecfa2c4e4c47426efb), e22 (traza 94303cad01ea16c6d0fc7060d42e930d).
- Por criterio: `C4`, 3 casos. Ejemplos: e28 (traza 02ffa8611e516a6de6181565fc80a694), e29 (traza 7816155ee168e9edc67f213c41456933), e32 (traza 0cf46b1ff263c399b8b9782f23e0b4b6).
- Por criterio: `C5`, 2 casos. Ejemplos: e28 (traza 02ffa8611e516a6de6181565fc80a694), e32 (traza 0cf46b1ff263c399b8b9782f23e0b4b6).
- Por criterio y tipo de peticion: `C4 en peticiones de tipo combinada`, 2 casos. Ejemplos: e29 (traza 7816155ee168e9edc67f213c41456933), e32 (traza 0cf46b1ff263c399b8b9782f23e0b4b6).
- Por criterio y tipo de peticion: `C6 en peticiones de tipo pieza`, 2 casos. Ejemplos: e22 (traza 94303cad01ea16c6d0fc7060d42e930d), e23 (traza 04b6ca3c6aabc4ac8df3bd871b8d4a95).
- Casos trampa que fallan: `pieza_sin_stock`, 3 casos. Ejemplos: e22 (traza 94303cad01ea16c6d0fc7060d42e930d), e28 (traza 02ffa8611e516a6de6181565fc80a694), e32 (traza 0cf46b1ff263c399b8b9782f23e0b4b6).
- Casos trampa que fallan: `trabajo_no_realizado`, 2 casos. Ejemplos: e34 (traza 1ed6033740465fa99ea0d025fc2412c5), e35 (traza 50def3e2492df32808bef6cb8cfcc461).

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

- C4 (3 casos): Operaciones que faltan o sobran respecto al manual. Revisar el fragmentado del RAG y que se use `intervalo_mantenimiento` en las revisiones por km.
- C5 (2 casos): Diagnostico presentado como seguro, revision presencial sin marcar o tema ajeno atendido. Reforzar esas reglas en el prompt y el filtro de alcance.
- C6 (4 casos): Piezas sin stock sin avisar o formato incompleto. Revisar que las observaciones de `armar_presupuesto` lleguen al borrador final.
- El caso trampa `pieza_sin_stock` falla en 3 casos: el prompt no cubre bien esa situacion.
- El caso trampa `trabajo_no_realizado` falla en 2 casos: el prompt no cubre bien esa situacion.
- C4 en peticiones de tipo combinada: 2 casos, un tipo de peticion concentra el fallo.
- C6 en peticiones de tipo pieza: 2 casos, un tipo de peticion concentra el fallo.

## Langfuse

Trazas de la version en Langfuse: 60, con puntuacion `evaluador`: 55. Trazas de los resultados locales presentes en Langfuse: 44 de 44.
