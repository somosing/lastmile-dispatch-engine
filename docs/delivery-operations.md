# Delivery operations and recovery

This is an independent demonstration using synthetic orders. It extends the existing batch planner with a delivery history and a local dashboard. It does not reproduce flaschenpost's private systems or establish that a specific issue occurs in them.

## What this extension does

1. Submit a batch to the existing planner and wait for completion.
2. Import planned stops into delivery records with a driver, order reference, optional address and item list, quantities and promised time.
3. Record arrival, a failed attempt and its reason from the assigned driver's account.
4. Let the care team find the order by reference or driver, inspect the event history, and schedule a retry.
5. Record a later delivery or a cancellation. The record remains searchable after a failure or a change of calendar date.

The delivery API uses a version per order and a client-generated event ID. A repeated event with the same ID and payload is accepted without creating another event. Conflicting updates return HTTP 409. The database transaction locks the delivery while checking its version. The history is append-only through the API.

For a failed attempt, Care can request a recovery proposal. The planner tries inserting the stop at every position in the same vehicle's remaining sequence. It checks service completion against each promise and the return against the shift end. It selects the shortest feasible proposal. The existing sequence stays fixed. OSRM batches use a directed OSRM table; approximate batches use the configured geometric model.

The proposal includes the route, predicted times, the version snapshot and an append-only baseline. The proposal endpoint leaves the route unchanged. Use the [operations console](operations-guide.md) to approve and publish a revision. The original /care screen can still record a manual retry without reordering stops.

## Planning against the promise

Set `hard_deadlines: true` in a batch to require modeled service completion by each order's deadline. The greedy and OR-Tools planners and the independent evaluator apply the constraint. Orders that cannot be planned can be dropped, so callers must inspect `dropped` and arrange a separate operational response.

All batch times are seconds from the supplied planning epoch. The import receives that epoch as `dispatch_at`. Compute each deadline from its actual promise before submitting the batch. For example, an immediate order confirmed at 14:00 with a 120 minute promise has a 16:00 deadline. If the planning epoch is 14:20, its deadline is 6000 seconds. A scheduled order uses its promised window. A model cannot guarantee actual arrival when conditions change.

## Run locally

From the repository root, with Docker Compose available

```bash
docker compose -f docker-compose.yml -f compose.delivery-demo.yml up --build -d
python3 scripts/demo_delivery_recovery.py
```

Open [the local care dashboard](http://127.0.0.1:8000/care). Enter `demo-care-token` to search all deliveries, or `demo-driver-token` to see driver-1's deliveries. Search for the reference printed by the script. The demo tokens are public examples for local use only. The API binds to loopback in the existing Compose setup. The script creates a fresh synthetic batch on each run.

The script submits a plan, imports its stop, records a failed attempt, retrieves it as care, schedules a retry and records delivery after the retry time. The dashboard can show the history and submit further valid actions. The existing dispatch dashboard remains at the root URL.

## API

| Method and path | Purpose |
| --- | --- |
| POST /v1/delivery-runs/{batch_id}/import | Import a completed batch with a driver for each used vehicle |
| GET /v1/deliveries | Search by exact order reference, driver or status |
| GET /v1/deliveries/{id} | Read the delivery and its ordered history |
| POST /v1/deliveries/{id}/recovery-options | Evaluate retry positions using the current location and earliest retry time |
| POST /v1/deliveries/{id}/events | Record a permitted state change |

Import requires a care token. An identical import is repeatable; changing the import details for the same batch returns HTTP 409. Driver tokens can read only their assigned deliveries and record driver actions. Care tokens can schedule retries and cancel. Send the latest version and a new UUID for each new action. Reuse that UUID and the identical payload when retrying a request after a network error.

## Boundaries and next steps

The import path starts with static plans. Publication revises the remaining sequence on the same vehicle. The wave demo reserves stock separately. Neither workflow transfers goods between vehicles or confirms customer consent. The proposal assumes the vehicle carries all remaining goods and uses a fixed travel model without live traffic. Other failed or in-progress stops require manual review. The interface uses polling and a local token map. The original dispatch endpoints are intended for local use.

A production design needs identity management, authorization across depots, encrypted transport, secret management, defined retention and deletion policies, protected audit storage, and a reviewed process for customer communications. Driver devices need an offline queue and conflict handling. Further work includes shared warehouse inventory, returns, reassignment, live route notifications and customer communication.

## Earlier experiment and further evaluation

Compare the existing static planner with a version that replans affected routes after a failure. Use the same synthetic orders, fleet, travel matrix and disruption seeds for both. Report on-time completed deliveries over all accepted orders, unplanned orders, distance, recovery time and the number of manual interventions. Include cases with an unavailable customer, a missed time window, a vehicle failure and a midnight transition. Publish the assumptions and measured results when the experiment has been run.

A first synthetic experiment compares appending a failed stop with inserting it into a fixed nearest-neighbor route. Run

```bash
uv run python scripts/simulate_recovery.py --scenarios 100 --seed 42
```

In the recorded run, 20 of 100 append plans were feasible and 39 of 100 had a feasible insertion. In the 20 scenarios where both were feasible, the insertion plans covered 6.54% less modeled distance in aggregate. The inputs are synthetic and the comparison uses a simple baseline. These figures do not measure performance at flaschenpost. The full output is in [recovery-simulation.json](recovery-simulation.json).

## Public background

- [flaschenpost delivery windows](https://www.flaschenpost.de/info/dein-lieferzeitfenster) describes 120 minute and advance delivery options.
- [Grofers warehouse to doorstep](https://blinkit.com/blog/journey-of-an-order-from-the-grofers-warehouse-to-your-doorstep/) is a 2017 description of route planning, loading and driver views from the company now known as Blinkit.
- [Zomato POS delivery flow](https://www.zomato.com/developer/integration/docs/getting-started/development-for-integration/live-order-flow/restaurant-confirms-order/zomato-logistics/) describes assignment, pickup and delivery updates.
- [Zomato ETA engineering](https://www.zomato.com/blog/the-accurate-eta-to-customer-satisfaction-part-one/) describes ETA inputs and evaluation.

These public descriptions inform the example. They do not establish the current internal architecture or performance of any company.
