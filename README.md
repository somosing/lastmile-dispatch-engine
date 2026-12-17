# LastMile Dispatch Engine

[Field operations and 30-day grocery dispatch comparison](docs/field-operations.md)

**Before upgrading an existing deployment**, read the [0010 maintenance procedure and production readiness review](docs/production-readiness.md).

## Production-style operations

[Upgrade the local stack and review the production-readiness plan](docs/production-operations.md). The live board preserves open work and unresolved handovers while paging completed orders. A reproducible synthetic benchmark compares it with a full-history view.

## Connected operations

[Upgrade the markt stack and run a complete order](docs/connected-operations.md). Configure driver shifts, vehicle payloads and private address coordinates. Verify packs, replan from GPS, collect cash less Pfand and reconcile the handover.

In 100 synthetic waves, the configured fleet scheduled 1,185 of 1,200 orders with zero audited slot, payload or shift violations. It used 278 routes versus 209 under uniform assumptions. [Experiment and limitations](docs/connected-operations.md#evidence-and-reproduction).

## Grocery ordering

[Set up the German storefront and SKU inventory](docs/groceries.md) for a mixed grocery and beverage order across five roles.
[Verify each pack in the warehouse](docs/groceries.md#warehouse-verification) with printable SKU labels, saved counts and a server-side packing check.

## Kubernetes deployment

[Deploy the API and workers with Helm](docs/deployment.md). The managed profile restricts legacy routes and protects operator endpoints. The chart needs external PostgreSQL, Redis and runtime secrets.

## Demand planning and road routing

[Run the forecast and optional OSRM road planner](docs/forecast-and-roads.md). Compare hourly demand predictions against a previous-day baseline and test travel-time scenarios.

## Driver app and tracking

[Try the mobile driver workspace](docs/driver-tracking.md). Drivers can voluntarily share their latest position with dispatch during active deliveries.

## Organisation access

[Create an organisation and individual accounts](docs/organisation-access.md). Administrators manage members and roles from the dispatcher workspace. The local prototype supports revocable sessions and password changes.

## Dispatcher workspace

[Open the operations workspace guide](docs/operations-workspace.md) for the React dashboard, seeded demo and role workflow. It includes route views, workload, vehicle capacity and deadline risks.

![Dispatcher workspace](docs/operations-workspace.png)

## Recovering missed deliveries

[Run the five-role depot exercise](docs/depot-console.md#missed-stop-exercise). A driver reports a missed stop. Care checks a new time, dispatch sees revised stops and warehouse staff reconcile returned stock. On [1,000 synthetic cases](docs/depot-console.md#paired-experiment), searching retry positions kept all deadlines feasible in 879 cases compared with 735 when always retrying last.

## Depot console and staffing simulation

[Run the five-role demo](docs/depot-console.md) to follow one order from checkout through picking, dispatch and a failed delivery retry. Compare fleet sizes on 30 synthetic days.

![Dispatcher day simulation](docs/depot-day.png)

## Disruption recovery

[Try the fleet recovery demo](docs/disruptions.md) to compare keeping the original routes with reassignment after a van breakdown or simulated traffic slowdown. On the ten-order example, a 90-minute outage leaves seven orders feasible on their original vans. Replanning covers all ten.

A production-oriented, event-driven Python service for last-mile grocery and beverage delivery planning. It turns a capacitated vehicle-routing model into a durable asynchronous API with optimization benchmarking, route visualization and operational telemetry. Independent portfolio project; no affiliation with or use of proprietary flaschenpost data.

## Multi-vehicle fleet planning

[Open the fleet planning guide](docs/fleet-planning.md) to compare route assignments and reserve shared loading bays. Published routes feed the driver and Care screens.

In 100 synthetic backlogs, the adaptive planner scheduled 777 of 1,838 incoming orders, compared with 727 for first-fit. Intake and fleet constraints account for the remainder. [Experiment details](docs/fleet-planning.md#paired-experiment).

![Fleet route comparison](docs/fleet.png)

## Shared warehouse scheduling

[Open the warehouse demo guide](docs/shared-warehouse.md) to schedule orders against shared stock, pickers and loading bays, then hand loaded orders to the driver workflow.

In 300 synthetic backlogs, earliest-deadline scheduling accepted 7,174 of 11,235 orders versus 5,174 in input order. The experiment checks direct trips and excludes fleet contention. [Results and assumptions](docs/shared-warehouse.md#experiment).

## Can a driver retry a failed delivery and still finish on time?

In a synthetic test of 545 initially feasible routes, inserting a retry where it fit kept **395 routes feasible (72.5%)**. Putting it last kept **271 feasible (49.7%)**. Both policies used the same orders, deadlines and van. [Experiment design and limitations](docs/operations-guide.md#experiment).

[Run the local demo](docs/operations-guide.md) to accept orders, pick and load crates, dispatch a van, report a missed delivery and publish a revised route. The driver and Care team share a searchable delivery history. The delivery promise starts at acceptance.

![Care compares a retry at the end of the route with the best feasible position](docs/operations.png)

### Original dispatch service

**Release candidate v0.3.0:** v0.2.0 was verified on the developer's Ubuntu laptop (7/7 automated tests, 11 completed smoke-test batches including ten concurrent clients, successful idempotency/conflict tests, healthy PostgreSQL/Redis/API/Grafana and Prometheus scraping). This candidate adds road routing, tracing, acceptance tests and a browser dashboard. New infrastructure, tests and benchmark results must be verified before tagging it as a stable release.

## Measured optimization results

Historical v0.1/0.2 experiment: 100 paired synthetic Cologne-area scenarios, 20 seeds each, 20–500 orders, 17,400 submitted orders per strategy, two-second OR-Tools search limit. Actual measurements, not live delivery performance.

| Metric | Greedy | OR-Tools GLS |
|---|---:|---:|
| Aggregate fleet distance | 25,241.53 km | 19,669.89 km |
| Aggregate objective | 55,618,436 | 29,700,203 |
| Mean scenario SLA | 84.24% | 96.33% |
| Order-weighted SLA | 91.40% | 92.72% |
| Dropped orders | 0 | 0 |

22.1% lower aggregate distance and 46.6% lower objective versus greedy. At 500 orders GLS had worse SLA and worse objective in 13/20 scenarios. Adaptive selection addresses objective regressions by retaining a validated greedy candidate. It does **not** guarantee higher SLA or globally optimal routes. See [historical report](benchmarks/benchmark_report.md), [raw measurements](benchmarks/results/phase1-full.jsonl), and [model/evaluation protocol](docs/mathematical_model.md). No adaptive performance result is claimed until measured.

## Quickstart

Prerequisites: Docker Engine + Compose v2, Python 3.12 and uv. All exposed service ports bind to localhost. Run the lock-generation step after upgrading from v0.2.0; commit the refreshed lockfile before publishing. The repository's local Docker build uses the lockfile.

```bash
uv sync --python 3.12
uv run pytest -q
docker compose up -d --build
uv run python scripts/smoke.py
```

| Interface | Address |
|---|---|
| Dispatch control room | http://127.0.0.1:8000/ |
| OpenAPI / Swagger | http://127.0.0.1:8000/docs |
| Prometheus | http://127.0.0.1:9090 |
| Grafana | http://127.0.0.1:3001 |
| Jaeger | http://127.0.0.1:16686 |

Open the control room, generate a scenario, submit it, inspect batch status, KPIs, route-stop map, assignments, and download GeoJSON. No hardcoded results. Grafana is pre-provisioned; Jaeger receives explicit API, relay and worker spans. The route map connects stops geographically (not street polylines). All input data in the demonstration is synthetic.

## API example

```bash
curl -fsS http://127.0.0.1:8000/v1/dispatch/batches \
  -H 'Content-Type: application/json' \
  -H "Idempotency-Key: demo-$(date +%s)" \
  -d '{"depot":[50.94,6.96],"orders":[{"id":"a","lat":50.941,"lon":6.961,"grams":10000,"crates":2}],"vehicles":[{"id":"van-1","grams":600000,"crates":60}],"strategy":"adaptive","routing":"approximate","budget_ms":1000}'
```

Response is HTTP 202 after durable commit. Poll `GET /v1/dispatch/batches/{id}`; `COMPLETED` exposes `/routes` and `/kpis`. Same key + same validated payload returns the existing UUID; same key + changed payload returns 409. `/health/ready` indicates that new submissions can be durably stored; Redis/worker health is monitored separately.

## Architecture

```mermaid
flowchart LR
    Client --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    Relay[Durable job relay] --> DB
    Relay --> Redis[(Redis)]
    Redis --> Worker[Celery prefork workers]
    Worker --> DB
    Worker --> Solver[Greedy / OR-Tools / Adaptive]
    Worker --> OSRM[Optional local OSRM]
    API --> Prom[Prometheus]
    Prom --> Grafana
    API --> Jaeger
    Relay --> Jaeger
    Worker --> Jaeger
```

- Integer units; dual vehicle capacity, hard earliest service and shift end, soft deadlines, service duration and indivisible order/drop constraints. Independent route feasibility checker recomputes objective and KPIs.
- Atomic batch and job-intent persistence; row-lock claims, fencing tokens, fixed 120 s leases, at-least-once publication, bounded retries. No exactly-once computation claim.
- PostgreSQL snapshots, Redis broker, CPU-bound prefork workers. Explicit W3C trace propagation via persisted parent and broker headers. Durable aggregate telemetry and HTTP latency histograms.

See [architecture and decisions](docs/architecture.md), [mathematical model](docs/mathematical_model.md) and [operational runbook](docs/runbook.md).

## Real road-network routing

Approximate mode is available immediately. For OSRM mode, prepare the optional graph from Geofabrik's Cologne-region extract (download and preprocessing require disk/RAM/CPU):

```bash
bash scripts/prepare_osrm.sh
uv run python scripts/road_smoke.py
```

Select `routing: osrm` in API or UI. Directed CH car distance and duration tables are used without substituting straight-line estimates on failure. Max 99 orders plus depot in road mode; approximate mode supports up to 1000 orders. Fixed map snapshot, not live traffic. Graph artifacts are not committed. Data: © OpenStreetMap contributors, ODbL, [Geofabrik download](https://download.geofabrik.de/europe/germany/nordrhein-westfalen/koeln-regbez.html).

## Verification and reproducible evaluation

```bash
uv run pytest -q
uv run python scripts/smoke.py
uv run python scripts/load_test.py --batches 30 --clients 12 --orders 30
uv run python scripts/trace_smoke.py
# Dedicated local stack only: interrupts Redis and workers, preserves data.
uv run python scripts/fault_test.py --confirm-local
uv run python benchmarks/run.py --seeds 20 --orders 20 50 100 200 500 --budget-ms 2000 > benchmarks/results/phase3-full.jsonl
uv run python benchmarks/report.py benchmarks/results/phase3-full.jsonl --output benchmarks/phase3_report.md
```

The benchmark runner also supports `--cities cologne munster berlin`, `--stress`, `--strategies`, and up to 1,000 orders. Keep the historical phase-1 report separate: matrix caching and different search budgets affect timings. `bash scripts/verify_release.sh --all` runs the complete acceptance sequence including the road graph and browser test; omit `--all` for core backend checks or use `--roads` for core + road checks. CI runs basic Ruff correctness checks, records pytest coverage, and uses real Docker Compose services for end-to-end/load/fault/trace/browser checks; the road workflow is manually triggered due to graph preprocessing. Optional local browser acceptance: `uv sync --group browser`, `uv run --group browser playwright install chromium`, then `uv run --group browser python scripts/browser_smoke.py`. The screenshot is generated from the live service, not mock data. Tests must pass before publishing a stable tag. No current claim of test coverage percentage or CI success. See [validation status](docs/validation.md).

## Production boundary

This is a local, single-depot static dispatch service, not a commercial fleet-management system. No live GPS, customer accounts, dynamic rerouting, multi-tenant authentication, live traffic, cloud/Kubernetes deployment, or real delivery data. Routes are planned batches, not delivery execution. Synthetic utility weights require calibration to business costs. Runtime depends on problem size and hardware; the OR-Tools search limit is not an end-to-end deadline. The development stack has default local credentials and no TLS/auth; do not expose publicly. Production rollout needs security review, database backups, capacity testing with real workloads, retention and incremental metrics, and operational SLOs.

MIT license for original source code; dependencies and OSM data retain their own licenses.
