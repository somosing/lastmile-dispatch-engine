# One order across five roles

From the repository root, start the stack and create one isolated demonstration depot.

```bash
sudo docker compose -f docker-compose.yml -f compose.delivery-demo.yml up --build -d
sudo docker compose exec -T api python -m dispatch_engine.demo_depot
```

Save the output privately. Each invocation creates a separate depot with new keys. Use the same set of keys for everyone in a demo. Only hashes are stored. No key is required from the older demo dashboards. Keep the service on loopback and use synthetic data.

Open [the console](http://127.0.0.1:8000/console) in five tabs. Sign in with a separate key per tab. Refreshing the browser signs you out. In-app Refresh preserves the key. Updates appear within five seconds.

| Tab | What to do |
| --- | --- |
| customer-1 | Place an order for four crates. The original delivery deadline is two hours from acceptance. |
| warehouse-1 | Start picking, then confirm packing. |
| dispatch-1 | Plan and assign. Check the driver number and initial ETA. |
| driver-1 | With a single fresh order, choose Customer absent. |
| care-1 | Inspect the history and authorize a retry once the customer is available. |
| driver-1 and customer-1 | Record delivery and observe the same order and history from the customer tab. |

To exercise three drivers, start a fresh depot and place a 12-crate order from each of three customer accounts. Pack all three before dispatching. Each van holds 20 crates. The fourth customer account can test cancellation before picking.

## Architecture and limits

Each browser calls FastAPI with its own bearer key. The server resolves the depot, identity and role from a hashed credential and filters reads and updates. PostgreSQL serializes changes to one depot record. Each order has its own version and event list. Repeating a customer request with the same key and payload does not reserve stock twice. The console uses the existing fleet algorithm synchronously. The separate asynchronous dispatch service still uses Redis and Celery.

The earlier simulation boards are separate datasets. This console uses role-specific views over its own shared state. The warehouse confirms picking manually. Dispatch considers up to 30 packed orders and free drivers per call. Bay schedules are estimated within each call. A driver becomes free when no assigned or absent stops remain. Care authorizes a same-driver retry manually. This does not update the initial ETA or invoke fleet recovery. Addresses are five sample zones. There are no payments, GPS or customer notifications outside the console.

This is a local portfolio demo. Priorities before a real pilot include managed login and revocation, protected network access for all routes, separate indexed order and event tables, persistent trip reservations, delivery confirmations, monitoring and retention policies. Never expose the local stack or demo credentials to the internet.

## Staffing experiment

Choose **Day simulation** in the dispatcher tab. The simulation runs independently of the orders entered in other tabs. The horizontal axis shows hour of day. Each pair of bars compares incoming orders and estimated completions. Hover for counts.

Run `python scripts/day_experiment.py` from the activated environment. [Recorded results](day-results.json) compare identical demand seeds 0–29. Each ten-hour shift receives 110 synthetic orders uniformly over the first eight hours. Two pickers, two bays and 600 crates are available. The planner reviews up to 30 urgent pending orders every ten minutes. Published bookings are fixed. Van utilization includes loading through return. No driver failures, breaks or live traffic are modeled.

| Vans | Adaptive scheduled | Coverage | Cost per scheduled order |
| --- | ---: | ---: | ---: |
| 2 | 2,440 | 73.94% | €10.57 |
| 3 | 3,296 | 99.88% | €9.90 |
| 4 | 3,300 | 100% | €11.70 |

Three vans using first-fit scheduled 3,059 orders. The adaptive policy scheduled 237 more with three vans. Adding a fourth van to the adaptive plan covered four more orders for €5,996.12 extra across the 30 shifts. The model assumes €20 per driver-hour, €18 per picker-hour and €0.35 per kilometer. These are illustrative assumptions, excluding overhead and the cost of missed orders. Modeled feasibility is distinct from observed delivery performance.

For the automated browser exercise with the stack running, install Chromium with `uv run --group browser playwright install chromium`, then run

```bash
sudo docker compose exec -T api python -m dispatch_engine.demo_depot | uv run --group browser python scripts/console_smoke.py
```
