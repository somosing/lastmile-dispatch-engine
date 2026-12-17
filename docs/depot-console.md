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

## Rotate a depot's credentials

From a trusted terminal, run the following command and enter the current dispatch key at the hidden prompt. Keep the newly printed keys private. This replaces all ten keys in the selected depot in one transaction. Other depots and orders are preserved. Previously authorized in-flight actions may complete. Sign out of open tabs and sign back in. Creating another depot does not invalidate existing credentials.

```bash
sudo docker compose exec api python -m dispatch_engine.demo_depot --rotate
```

## Missed stop exercise

Pack several small orders and plan once. On the first assigned stop select **Customer absent**. Dispatch sees the exception. Care can authorize an immediate retry or choose **Available in 15 min**. This assumes someone has independently confirmed availability. The driver must follow the revised sequence. The customer sees the updated ETA alongside the original ETA. A retry never resets the two-hour deadline.

The planner tries every insertion position on the same van while preserving the other stops' order. It starts at the last reported stop, checks completion deadlines and chooses the earliest depot return, breaking ties by distance. The model assumes a 25 km/h average, a 1.35 distance multiplier and two minutes of service per stop. Time windows are checked during planning. The demo allows manual arrival reports and cannot verify physical arrival.

If a retry cannot meet all deadlines, the API rejects the change. Care can **Request return**. After other stops are resolved, warehouse staff use **Confirm crates received** only on physical receipt. This adds stock once. No automatic refunds are issued.

## Paired experiment

Run `python scripts/retry_experiment.py` in the activated environment. Seed 42 generates 1,000 simulated missed stops, with a 15-minute wait for the customer, 17–60 minutes left on their deadline and one to four additional stops. Each additional stop has a randomly sampled 10–35 minutes plus ten minutes per preceding additional stop. Stops are sampled with replacement across five synthetic zones. Every strategy gets the same cases.

| Strategy | Cases satisfying all deadlines |
| --- | ---: |
| Wait and retry first | 257 |
| Append retry last | 735 |
| Search all positions | 879 |

Searching every position includes both alternatives by construction. The gain over appending is 14.4 percentage points for this distribution. Even without a retry, only 944 routes met their remaining deadlines. These are modeled feasible plans, not deliveries or measured savings. Evaluate with held-out trip histories and realistic location and travel-time errors before claiming business impact.

## Architecture and limits

Each browser calls FastAPI with its own bearer key. The server resolves the depot, identity and role from a hashed credential and filters reads and updates. PostgreSQL serializes changes using the depot lock and persists individual order and event rows. Each order has its own version and event list. Repeating a customer request with the same key and payload does not reserve stock twice. The console uses the existing fleet algorithm synchronously. The separate asynchronous dispatch service still uses Redis and Celery.

The earlier simulation boards are separate datasets. This console uses role-specific views over its own shared state. The warehouse confirms picking manually. Dispatch considers up to 30 packed orders and free drivers per call. Active loads reserve their bay across dispatch calls. Drivers become available once all their stops are delivered or returned. This simplifies return travel and ignores breaks. On installations upgraded from older versions, existing trips without booking times have no bay reservation. Addresses are five sample zones. There are no payments, GPS or customer notifications outside the console.

This is a local portfolio demo. Priorities before a real pilot include managed identities and credential expiry, protected network access for all routes, shift and return-to-depot tracking, delivery confirmations, monitoring and retention policies. Never expose the local stack or demo credentials to the internet.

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
