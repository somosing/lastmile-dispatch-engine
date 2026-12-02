# LastMile Dispatch Engine — optimization foundation

Work in progress, not a production release. The current component models single-depot delivery batches with heterogeneous vehicle capacities, hard earliest service times and shift limits, soft arrival deadlines, indivisible orders and drop penalties. Distance is a Haversine-based approximation, not a road network. Units are integer metres, seconds, grams and crates. SLA is the fraction of all submitted orders served on time (drops count as missed). The objective is metres + weighted late seconds + weighted dropped orders. Both solvers share an independent route feasibility and KPI evaluator.

## Run

```sh
uv sync
uv run pytest -q
uv run python benchmarks/run.py --seeds 20 > benchmark.jsonl
```

The OR-Tools budget bounds its search, not matrix construction or result validation. No fallback is silently attributed to OR-Tools. The greedy strategy and independent checker passed three local tests; OR-Tools could not be installed in the offline build environment and remains unverified. Benchmark results are not claimed. The seeded scenarios are synthetic, not company data.

## Remaining release gates

- Verify OR-Tools and add independent edge-case and property tests.
- Build FastAPI, PostgreSQL migrations, transactional outbox, broker and recoverable workers.
- Validate real infrastructure integration, duplicate delivery, concurrency and worker loss.
- Build deployment, monitoring, tracing and operational dashboard; integrate road-network routing.
- Run paired solver benchmarks, load tests and document measured results.

## v0.2.0 distributed service (implementation pending runtime verification)

Run `docker compose up -d --build` and then `uv run python scripts/smoke.py`.
API docs: http://localhost:8000/docs; Prometheus: http://localhost:9090; Grafana: http://localhost:3000 (local default login admin/admin). Do not expose this unauthenticated development stack publicly.

The API persists a job-intent row transactionally. A relay republishes queued jobs until claimed. Workers lock rows, assign a lease and fencing token, and commit results only if the token still matches. Expired leases are recovered; three attempts maximum. This provides at-least-once delivery with fenced result writes, not exactly-once computation. Payloads/results are JSON snapshots rather than normalized order/route tables. The relay publishes while holding a row lock; broker downtime may delay polling but does not lose committed jobs. Fixed lease exceeds task hard timeout; no heartbeat. Metrics aggregate persisted results on scrape; a production deployment should use incremental aggregates for large histories. API readiness checks the durable submission database, not broker availability. Haversine-based travel estimates remain synthetic; OSRM, distributed tracing, authentication and route map UI are not implemented. Adaptive uses greedy fallback and shared objective; its total runtime exceeds the OR-Tools search budget. See benchmarks/benchmark_report.md for measured phase-1 results.
