# Shared warehouse scheduling

The warehouse demo models one depot with a shared stock of water crates, a configurable number of pickers and loading bays. All incoming orders have a 120-minute promise from acceptance. Time advances in the demo when you press a button.

## Run locally

From the repository root, start the existing Compose stack with the demo credentials.

```bash
sudo docker compose -f docker-compose.yml -f compose.delivery-demo.yml up --build -d
sudo docker compose -f docker-compose.yml -f compose.delivery-demo.yml ps -a
```

Open [Shared warehouse](http://127.0.0.1:8000/warehouse). The migration should finish with exit code 0.

1. Choose **Create depot** with the default settings.
2. Choose **Load 8 sample orders**. The sample includes orders already waiting before they reach the depot. The scheduler rejects any that cannot meet the direct-trip estimate.
3. Inspect the resource schedule. Green blocks show picking and packing. Blue blocks show loading. The red line shows the simulated time.
4. Advance by 15 minutes. Orders move through picking, loading and loaded stages. You can cancel an order while it is still queued.
5. Advance another 15 minutes if needed. Select loaded orders with time remaining and at most 20 crates in total. Choose **Dispatch selected to driver**.
6. Open the wave link, then open the driver route. The existing Care workflow can handle a failed delivery.

A depot created here is shared by clients opening its URL with the same ID after `#`. Creating a new depot starts a separate simulation. The older Operations page still supports independent demo waves.

## How scheduling works

| Component | Purpose |
| --- | --- |
| [Scheduler](../src/dispatch_engine/warehouse.py) | Finds a free picker interval and then a free loading-bay interval. Reserves stock only when the order passes the direct-trip deadline check. |
| [Warehouse API](../src/dispatch_engine/warehouse_api.py) | Saves the clock, stock and reservations in PostgreSQL. Locks the depot row during updates and checks the version to prevent conflicting changes. |
| [Operations handoff](../src/dispatch_engine/operations.py) | Plans a van route for selected loaded orders using the remaining promise time. Publishes the stops to the existing driver workflow. A failed plan leaves the warehouse unchanged. |
| [Warehouse screen](../src/dispatch_engine/warehouse.html) | Shows stock, resource intervals, order stages, rejected orders and orders at risk. |

Picking and packing share one resource interval. Loading uses a separate bay. Both durations include a fixed setup time and a time per crate. Intervals can touch at their boundaries. New orders can fill free gaps. Existing reservations remain fixed.

The scheduler checks direct travel at 25 km/h using straight-line distance multiplied by 1.35, plus two minutes of service. This is a lower-bound screening estimate within the travel model. Multiple orders can compete for the same van. The handoff runs the route planner and can still fail. The simulated remaining time is transferred to a wall-clock deadline when the wave is dispatched.

## Experiment

Run the paired experiment with the Python environment activated.

```bash
python scripts/warehouse_experiment.py --days 300 --seed 42
```

[Recorded output](warehouse-experiment.json) covers 300 synthetic backlogs and 11,235 orders. Each policy receives the same orders, two pickers, one loading bay and 160 crates. All orders are available at time zero with different ages. The policies keep existing reservations fixed and reject orders that fail the direct-trip check.

| Policy | Accepted | Rejected | Accepted share |
| --- | ---: | ---: | ---: |
| Input order | 5,174 | 6,061 | 46.05% |
| Earliest deadline first | 7,174 | 4,061 | 63.85% |

The difference is 17.80 percentage points in this experiment. Each order is checked independently for travel. The experiment excludes fleet contention and actual delivery outcomes. It does not establish a real on-time delivery rate or performance at flaschenpost. Earliest deadline first is a heuristic and can lose to other policies on different workloads.

## Verification

With the stack running, these checks use synthetic data.

```bash
pytest -q
python scripts/warehouse_race.py
uv run --group browser playwright install chromium
uv run --group browser python scripts/warehouse_smoke.py
```

The race check submits two concurrent reservations to the same depot and verifies that one update is rejected as stale. The browser check creates a depot, advances the clock, dispatches two orders and completes them in the driver screen.

![Shared warehouse screen](warehouse.png)

## Boundaries

The demo uses a simulated clock, one SKU and one van per handoff. The scheduler has no live picker telemetry, automatic rescheduling, loading dock vehicle occupancy or returns process. Cancellation is allowed before picking starts. Orders that become infeasible after picking need manual review. The dashboard uses public local demo tokens. Use synthetic data only.

The next increment can schedule multiple vans over time and compare full fleet plans after delays, including the cost of rejected orders.
