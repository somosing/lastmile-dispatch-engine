# Local operational runbook

## Startup

```bash
uv sync --python 3.12
docker compose up -d --build
docker compose ps -a
uv run python scripts/smoke.py
```

Migration container must exit 0. API readiness checks the dispatch table. PostgreSQL and Redis should be healthy. If services are created but not running, inspect `docker compose up -d` output and `docker compose logs --tail=100 api migrate worker relay`. Grafana is on host 3001 (not 3000). API is 8000, Prometheus 9090, Jaeger 16686. Ports bind only to loopback. Local Grafana default credentials may prompt password change. This stack is not meant for public exposure.

## Troubleshooting jobs

```bash
docker compose logs --tail=100 worker relay
curl -fsS http://127.0.0.1:8000/metrics
```

Check status/attempts through API. If broker is unavailable, durable requests remain QUEUED; restore Redis and relay. If worker dies during RUNNING, the claim expires after 120 seconds and relay republishes; do not delete the database. A batch that fails three times remains FAILED with an error type. A terminal batch is immutable; resubmit corrected input with a new key. Check Jaeger service `dispatch-worker`, operation `dispatch.solve` and tag `batch_id` for API/publish/worker correlation. Database loss is outside this failure model; use backups in production.

## Fault and load tests

Only on this dedicated local development stack, with no important active jobs:

```bash
uv run python scripts/load_test.py --batches 30 --clients 12 --orders 30
uv run python scripts/trace_smoke.py
uv run python scripts/fault_test.py --confirm-local
```

The last script stops/restarts Redis and SIGKILLs the worker during an active job. It verifies broker recovery, a second attempt after lease expiration, and a duplicate task claim no-op against the DB. The script restores the affected services in `finally`; it does not delete volumes. Recovery includes the fixed lease period and solver runtime. Load timing is local/polling-inclusive, not a production SLO. JSON evidence in `benchmarks/results/` should be reviewed before publication.

## Browser acceptance

`uv sync --group browser`, `uv run --group browser playwright install chromium`, then `uv run --group browser python scripts/browser_smoke.py` submits a real batch, checks route filtering, table and GeoJSON, and writes a screenshot to `docs/images/dispatch-dashboard.png`.

## Road graph

`scripts/prepare_osrm.sh` downloads Geofabrik Regierungsbezirk Köln OSM PBF, records its SHA-256, extracts the car graph and contracts it for CH using the official OSRM image; it starts the `roads` Compose profile. This is a potentially resource-intensive preprocessing job; keep graph artifacts out of Git. Source snapshot changes over time; retain `source.sha256` with road test evidence. OSM data is © OpenStreetMap contributors (ODbL), distributed by Geofabrik. `uv run python scripts/road_smoke.py` requests the local directed table and validates resulting route KPIs. Default approximate mode does not require the graph.

## Shutdown / preservation

`docker compose --profile roads down` stops containers but preserves named data volumes. Do not add `-v` unless you explicitly intend to delete local databases. On a shared/borrowed machine, do not stop unrelated Docker projects. `data/osrm/`, `.venv/`, `.tools/`, credentials and logs should not be committed.
