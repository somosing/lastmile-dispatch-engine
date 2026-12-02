# System architecture and invariants

```mermaid
flowchart LR
    C[Dispatch UI / client] -->|POST 202| A[FastAPI]
    A -->|atomic batch + durable intent| P[(PostgreSQL)]
    R[Job relay] -->|poll / lock / recover| P
    R -->|batch UUID + W3C context| Q[(Redis)]
    Q --> W[Celery worker pool]
    W -->|claim + lease + fence| P
    W -->|directed matrix optional| O[OSRM CH car graph]
    W --> S[Greedy / OR-Tools GLS / adaptive]
    S --> V[Independent constraint + KPI evaluator]
    V -->|fenced transaction| P
    A -->|read status / routes / KPIs| P
    A -->|metrics| M[Prometheus]
    M --> G[Grafana]
    A --> J[Jaeger OTLP]
    R --> J
    W --> J
```

## State machine

`QUEUED -> RUNNING -> COMPLETED` or `RUNNING -> QUEUED` (retry/expired lease) or `RUNNING -> FAILED` (3 attempts exhausted). Terminal batches are not claimed again. `QUEUED` rows are also the transactional job intent; publishing is repeated every 30 s until claimed. Workers acquire a PostgreSQL row lock, increment attempts and assign a random fencing token and 120 s lease; their commit must match the token and RUNNING state. The hard Celery timeout is 100 s, soft timeout 90 s, Redis visibility timeout 180 s. A process killed during work can be recovered after lease expiry. No heartbeat; no exactly-once computation promise. This design handles the DB/broker dual-write gap without an independent outbox table. At-least-once delivery is acceptable because completed writes are fenced and claims are idempotent.

## Decisions and trade-offs

- **AD-001: Separate CPU and HTTP.** Return 202 only after durable DB commit. CPU-bound OR-Tools executes in Celery prefork processes, not the async web event loop. Current SQLAlchemy is synchronous and FastAPI sync endpoints run in its threadpool; async job processing does not mean async DB I/O.
- **AD-002: Durable intent in the batch row.** Keeps state and job intent atomic; relay holds a lock while publishing. Broker calls have connection/socket timeouts. At higher scale use a dedicated outbox table, short claim transactions and partitioned dispatch.
- **AD-003: Immutable request/result snapshots.** Convenient for reproducibility and replay; no mutable order lifecycle, normalized CRUD tables or driver app. Unique idempotency key and payload fingerprint; default approximate mode omitted from the hash to preserve v0.2 compatibility.
- **AD-004: One objective and independent validation.** Greedy and OR-Tools use identical distances, time windows and penalties. Adaptive chooses minimum objective, breaking ties by SLA; it is not an SLA-dominance guarantee and runs both solvers. Explicit search budget excludes matrix creation and validation. Matrix computed once per problem; benchmarks start each strategy from a fresh cache.
- **AD-005: Explicit routing mode.** Approximate mode uses Haversine times with an urban factor and constant speed. OSRM uses a fixed local CH car graph and directed distance/duration matrices. No silent fallback when roads requested; missing/unreachable locations fail/retry. Road mode bounded to 99 orders, approximate mode 1000. OSRM graph is not live traffic. The UI shows route-stop connections, not turn-by-turn road geometry.
- **AD-006: Durable metrics.** SQL aggregation over completed batch results avoids prefork process counters being lost. The histogram/gauges are for the persisted history; deleting data changes them, full scans eventually require incremental aggregation. HTTP process-local counters reset on process restart.
- **AD-007: Distributed trace.** W3C traceparent stored in PostgreSQL, propagated in relay publication headers and extracted by the worker. Jaeger all-in-one holds traces in memory for local debugging. This is explicit span instrumentation (HTTP, publish, solve, matrix, search), not automatic SQL/Redis spans.
- **AD-008: Deployment.** Compose is the tested topology. Locked Python dependencies and non-root container user. No Kubernetes/cloud deployment claimed. Loopback-only exposed ports, local default credentials; no user authentication, TLS or multi-tenancy. Do not expose it on a public network.

## Request semantics

`POST /v1/dispatch/batches` requires `Idempotency-Key`. A repeated key with semantically identical validated JSON returns the same batch UUID; a different payload yields 409. Input units: metres (distance output), seconds relative to batch dispatch time, integer grams, whole crates. All submitted orders are indivisible. `GET /v1/dispatch/batches/{id}` returns status, attempts, timestamps and result; `/input`, `/routes`, `/kpis` provide detail. `/health/live` checks API process; `/health/ready` checks durable database submission, not broker/solver health. `GET /v1/dispatch/batches?limit=20` lists recent batches. `GET /` is the dashboard.
