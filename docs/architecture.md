# Architecture

```mermaid
flowchart LR
    Client -->|Bearer key and chat request| API[FastAPI]
    API --> Admission[Authentication and quota admission]
    Admission --> Database[(SQLite)]
    Admission -. optional .-> Redis[(Redis)]
    Admission --> Adapter[Ollama adapter]
    Adapter --> Ollama
    Ollama -->|Streaming response| API
    API -->|Final token counts| Queue[(Durable usage queue)]
    Queue -->|Background reconciliation| Database
```

`api.py` handles the HTTP contract. `inference.py` admits requests, limits capacity, and tracks completion. `ollama.py` implements the inference engine interface in `contracts.py`. The application wires one engine at startup. `repository.py` owns database admission and reconciliation, `accounting.py` delivers durable usage events, and `admin.py` and `cli.py` manage users, keys, and models.

The gateway stores user and key metadata, model settings, and request usage. It stores key hashes and prefixes. Prompts, model output, and tool data are kept out of the gateway's database, usage queue, and operational logs.

Run one gateway process per database and usage directory. Startup marks abandoned requests as unknown and replays the local usage queue. That recovery assumes one process owns admission and reconciliation. The `InferenceEngine` interface is the starting point for future adapters. Multiple engines would also need routing and a contract for model capabilities, streaming, quota enforcement, and token accounting.
