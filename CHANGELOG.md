# Changelog

## Multi-vehicle fleet increment

- Add shared bay and vehicle reservations, adaptive route planning and driver handoff.
- Add paired fleet experiments, browser checks and concurrent publication tests.

## Shared warehouse increment

- Add persistent stock reservations, picker and loading-bay scheduling, and a simulated warehouse clock.
- Connect loaded orders to driver dispatch and add browser and concurrent reservation checks.

## 0.3.0 release candidate

- OSRM directed road travel matrices, explicit routing selection and fail-closed behavior.
- Reusable cached travel matrices and adaptive strategy selection reporting.
- Browser-based dispatch control room, recent batch listing and GeoJSON export.
- Persistent W3C trace context, OTLP export and Jaeger.
- Durable SQL-aggregated metrics and solver-duration histogram.
- Concurrent idempotency/load, broker outage, worker crash, duplicate replay and trace acceptance scripts.
- Expanded solver/adapter validation, benchmark reporting, lockfile-based containers, CI and runbooks.
- All additions require local acceptance; historical results retained unchanged.

## 0.2.0

Verified local distributed pipeline: PostgreSQL, Redis, Celery, durable relay, 7 tests, 11 completed smoke-test batches, Prometheus and Grafana health. Docker Compose with localhost service bindings. Historical optimization benchmark recorded.

## 0.1.0

Pure domain model, greedy and OR-Tools solvers, independent feasibility checking and seeded benchmark runner.
