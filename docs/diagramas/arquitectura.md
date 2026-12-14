# Diagrama de arquitectura

Componentes y flujo de datos de una peticion. Descripcion tecnica en [../dev/arquitectura.md](../dev/arquitectura.md).

```mermaid
flowchart TD
    C[Cliente: texto libre] --> UI[Interfaz Gradio app/app.py]
    UI --> P[pipeline.run_verified]
    P --> S{Filtro de alcance scope.py sin LLM}
    S -- ajena a las motos --> FA[Borrador fuera_de_alcance sin gasto]
    S -- dentro o dudosa --> A[Agente DeepAgents agent.py]
    A --> LLM[LLM via OpenRouter]
    A --> T[Herramientas tools.py]
    T --> R[buscar_manual RAG Chroma]
    T --> D[Catalogo y tiempos CSV]
    T --> K[Calculo determinista armar_presupuesto y calcular_total]
    UI --> G[Guarda el borrador en salidas/borradores]
    A --> B[Presupuesto estructurado]
    B --> V[Verificador verifier.py]
    V --> CD[C1 C2 C3 C6 en codigo]
    V --> J[C4 C5 en codigo o LLM juez]
    V --> UI
    FA --> UI
    UI --> H[Mecanico: aprobar, editar o rechazar]
    P -.-> LF[Langfuse: trazas y puntuaciones]
    H -.-> LF
```
