# Production-style operations

## What changed

The live board now loads all open orders, the latest 50 terminal orders and every outstanding or disputed cash handover for dispatch and warehouse staff. Order history uses a descending order-number cursor. Customers and drivers can only read their own orders. The board may include old unresolved handovers, so its size depends on the number of open exceptions and live orders.

Dispatch can resolve a cash discrepancy with a reason. The original count and variance remain recorded. Resolution is a manual acknowledgement and does not change cash totals or perform a refund.

Lifetime delivery counts are updated in the same transaction as the delivery event. The on-time measure compares the delivery event timestamp with the order deadline. The migration backfills these counts and handover flags from existing records. Changes to order actions now read the target and relevant driver work.

## Upgrade the local markt project

Pause all clients and ensure no other process writes to the database. The script supports standard Compose projects on schema 0011–0013. It builds images, stops local writers, takes a private backup, restores it to a temporary database, migrates and starts the services. On failure it leaves writers stopped. Keep the backup and investigate before restarting. Custom deployments require their own maintenance procedure.

```bash
cd ~/Projects/lastmile-dispatch-engine
git fetch origin
git switch --track origin/feature/paged-operations
uv sync --locked
bash scripts/upgrade_markt.sh
```

Open [Operations](http://127.0.0.1:8000/ops). The upgrade preserves existing organisations and stock. Do not import the catalogue again.

Run the read-only projection audit after the migration. It scans order data and can be expensive on a large database.

```bash
sudo docker compose -p markt exec -T api python -m dispatch_engine.projection_check
```

An `ok` value of `false` exits with status 1. The audit reports counts without customer addresses. It never repairs data. Use a verified backup and investigate discrepancies before any manual repair.

## Reproduce the synthetic benchmark

```bash
uv run python scripts/history_benchmark.py --orders 10000 --runs 5 --seed 42
```

The script generates fictional orders in a temporary SQLite database and deletes it on exit. It compares serializing all orders with serializing the live board. It includes query, Python processing and JSON encoding time. It excludes HTTP, authentication, browser rendering and network latency. Results depend on the machine.

[Measured results](history-results.json) on the development environment used five runs. The full-history view returned 10,000 orders and about 8.84 MB. The live board returned 448 orders and about 0.39 MB. Its median was 185 ms versus 4,896 ms for the full history. The 95th percentile from five runs is the slowest sample and is only a rough indication. The board retains old exceptions, so the reduction varies with workload. PostgreSQL was used separately for migration and runtime checks.

```bash
uv run --group browser playwright install chromium
uv run --group browser python scripts/paged_smoke.py
```

The browser smoke test starts a temporary local API and SQLite database. It checks operations, customer and warehouse history plus discrepancy resolution. It does not use the running markt database.

## Next steps for a supervised pilot

| Priority | Work | Evidence to collect |
| --- | --- | --- |
| 1 | Set service objectives and load-test PostgreSQL with realistic order arrival rates | Checkout p95 and error rate, queue age, lock waits, backlog and dispatch time |
| 2 | Integrate verified addresses, road travel and real shift attendance | Route error and on-time rate against held-out days |
| 3 | Add durable external order and notification integrations | Duplicate, delayed and out-of-order delivery tests, reconciliation reports |
| 4 | Harden access and data handling | TLS, identity provider, role review, retention and deletion tests, audit access |
| 5 | Rehearse recovery and operating procedures | Backup restore time, rollback drill, alerts, worker and routing outages |
| 6 | Pilot driver offline sync, proof of delivery and payment integrations | Conflict handling, recovery after connectivity loss, reviewed accounting flows |

The active board is intentionally complete. A surge of open work or unresolved exceptions can still make it large. Benchmark that case separately before setting capacity limits. These changes do not establish production security, real-world delivery performance or compliance.
