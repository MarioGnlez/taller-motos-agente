# Diagrama de los bucles

Los tres bucles obligatorios de la opcion B. El bucle de eventos (opcional) no esta implementado.

```mermaid
flowchart LR
    subgraph B1[Bucle 1 agente]
        direction TB
        P1[Peticion] --> P2[Extraer datos]
        P2 --> P3[Plan y herramientas]
        P3 --> P4[Borrador estructurado]
    end
    subgraph B2[Bucle 2 verificacion]
        direction TB
        V1[Verificador C1 a C6] --> V2{Aprobado}
        V2 -- no y quedan reintentos --> V3[Correcciones mas borrador anterior]
        V2 -- no y sin reintentos --> V4[Estado no_verificado]
        V2 -- si --> V5[Pendiente de revision]
    end
    subgraph B3[Bucle 3 mejora]
        direction TB
        M1[Dataset de 40 casos] --> M2[run_eval version v1]
        M2 --> M3[Trazas y puntuaciones en Langfuse]
        M3 --> M4[analyze_traces: informe de fallos]
        M4 --> M5[Cambios en prompt y herramientas: v2]
        M5 --> M6[run_eval version v2 y comparar]
    end
    P4 --> V1
    V3 --> P3
    V4 --> H[Persona revisa]
    V5 --> H
    H -. decision_humana .-> M3
```
