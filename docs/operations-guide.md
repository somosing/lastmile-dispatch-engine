# From warehouse to second attempt

This local exercise uses synthetic locations near Münster. A wave is a group of orders prepared and sent together. Use only synthetic data. Anyone with access to this demo can switch roles, and the original dispatch endpoints are open.

## Run the demo

From the repository root with Docker Compose installed, run

```bash
docker compose -f docker-compose.yml -f compose.delivery-demo.yml up --build -d
```

Open [Operations](http://127.0.0.1:8000/operations) after the API is healthy. Use the same URL including the wave ID after the # in a second tab to play both roles. Click **Refresh** to see changes from another tab.

1. Choose **New wave** and **Load 4 sample orders**. Alternatively, enter an order and choose its location. Acceptance reserves water crates from a pool of 24. A cancellation before dispatch releases the reservation.
2. Click **Advance each order one step** three times to pick, pack and load. You can also handle orders individually. A crate weighs 15 kg. The van holds 20 crates or 300 kg.
3. Choose **Optimize & dispatch**. A 14:00 order must finish by 16:00. If it leaves at 14:20 the planner has 100 minutes left, including two minutes of service. The planner compares greedy and OR-Tools routes and independently checks the constraints. If any order would be dropped the whole wave stays at the warehouse for review.
4. Choose **Open driver route**, **Arrived**, then **Customer absent**. The failed order stays visible. Open **Care**, search for its reference and check **History**. For a cross-wave search, use [Care search](http://127.0.0.1:8000/care) with the local token in compose.delivery-demo.yml.
5. Set the retry delay to 240 minutes and choose **Compare retries**. No position can meet the promise. Change the delay to 5 minutes to compare feasible options, or 0 to test immediately. Choose **Publish to driver**. Only use this option when the customer is available and the van is still at the failed stop. The API also accepts a different current location.
6. In Driver, record arrival and delivery at the revised stops. The retry cannot start before its allowed time. These clicks exercise state changes without simulating actual driving. The on-time counter reflects the timestamps of those clicks.

Stop the local stack with `docker compose -f docker-compose.yml -f compose.delivery-demo.yml down`. This preserves volumes.

## How the parts fit

| Part | Responsibility |
| --- | --- |
| [Wave API](../src/dispatch_engine/operations.py) | POST /v1/waves creates an isolated inventory pool. GET and POST /v1/waves/{id} read or change it. A version check prevents duplicate picking or unloading. |
| [Planning](../src/dispatch_engine/solver.py) | The small wave runs synchronously with a 250 ms search budget. The existing asynchronous multi-vehicle endpoint remains available for larger jobs. |
| [Delivery records](../src/dispatch_engine/delivery.py) | The wave, completed dispatch batch, assigned stops and first events commit together. Driver tokens limit the delivery view to assigned stops. Replaying a driver event ID with its original payload is safe. |
| [Recovery](../src/dispatch_engine/recovery.py) | Try every position for one failed stop. Keep other stops in order, wait for availability and check service completion and return to depot. Choose the shortest feasible distance, breaking ties by return time and position. |
| [Publication](../src/dispatch_engine/delivery.py) | POST /v1/deliveries/{id}/publish takes the location, earliest retry, version snapshot and approved sequence. It locks the vehicle’s deliveries, recalculates and rejects stale or infeasible approvals with HTTP 409. It updates the live stop numbers, ETAs and histories together. The original batch remains the initial plan. |

See the [delivery API guide](delivery-operations.md) for completed-batch imports, permissions, OSRM and manual retries. The local warehouse uses the Care account. PostgreSQL migrations 0003 and 0004 add delivery and wave tables.

## Experiment

**Question.** When a customer is absent, how often can the van still complete every delivery within the original promise and get back before shift end?

Run from the root with uv installed.

```bash
uv sync --locked --group browser
uv run python scripts/promise_experiment.py
uv run python scripts/simulate_recovery.py --scenarios 1000 --seed 42
uv run pytest -q
uv run --group browser playwright install chromium
uv run --group browser python scripts/operations_smoke.py
```

The browser check needs the running demo stack. It uses a 390 px viewport, tests an impossible retry, changes a delivery from another client, verifies stale publication fails, then replans and completes all four stops.

[Promise experiment](../scripts/promise_experiment.py) · [Recorded output](promise-experiment.json)

Seed 42 generates 1,000 nearest-neighbor routes of 6–12 stops. Orders were accepted 15–60 minutes before departure. Each has 120 minutes from acceptance. The van has 120 minutes left in its shift. Travel uses straight-line distance times 1.35 at 25 km/h, with 120 seconds of service. We exclude 455 routes already infeasible before disruption. On each remaining route one uniformly selected non-final stop fails after its service time. The customer becomes available again 5–25 minutes later. Both policies start at that stop with the same clock, load and remaining route.

| Measure | Retry last | Try every position |
| --- | ---: | ---: |
| Feasible routes among 545 | 271 | 395 |
| Feasible share | 49.7% | 72.5% |
| Remaining distance including depot return on the 271 jointly feasible routes | 5,033.918 km | 4,307.982 km |

Insertion recovered **124 additional routes**. Both policies failed on 150. The 14.42% distance reduction applies only to the 271 paired successes. Insertion includes the append option by construction. The experiment measures the size of that advantage against a simple baseline. It does not estimate a company's actual delivery rate, labor savings or performance against a full reoptimization.

The [earlier stress test](recovery-1000.json) draws independent remaining deadlines and includes routes that may already be infeasible. Its 190 versus 364 successes out of 1,000 answer a different question.

## Next increments

1. Replay new arrivals against a shared depot stock ledger, picker queues and finite loading bays. Measure the fraction of all incoming orders that can be promised and delivered on time, including rejections.
2. Compare insertion with full remaining-route optimization under travel delays and multiple failures. Track late minutes, mileage and changes to stops already shown to the driver.
3. Model van breakdowns, physical stock handoffs and returns. Add offline driver actions, authenticated staff roles, retention controls and customer consent before any real pilot.

Current waves have independent inventory, one SKU and one van. Acceptance checks stock only. Dispatch can discover an infeasible promise later. Cancellation after departure needs a separate returns process. There is no live GPS, automatic traffic feed or push notification. Demo tokens are intentionally public and unsuitable for deployment.
