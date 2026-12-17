# Production readiness

The intended first customer is a depot that already sells products and needs fulfilment and dispatch. The current platform is suitable for evaluation with synthetic data. A real pilot requires further integration.

## Database upgrade 0010

This release replaces the depot JSON array with indexed order rows and a separate event table keyed by depot, order reference and version. The migration preserves reference numbers, request keys, stock and order history. It requires PostgreSQL and a maintenance window. Old and new API versions cannot run together. Take and verify a database backup, pause client traffic and stop old writers before upgrading. Keep the database volumes.

For an existing local Compose deployment, run the following from the new branch after backing up.

```bash
sudo docker compose stop api worker relay
sudo docker compose build
sudo docker compose run --rm migrate
sudo docker compose up -d --wait
```

For Helm, scale old writers to zero before the migration hook. Do not rely on ordinary rolling updates across 0010. To reverse the schema, pause all writes again and run `alembic downgrade 0009` with the new image before restoring the older code. Rehearse on a copy first. Migration currently loads legacy arrays into memory.

## Checkout

Organisation accounts need at least one enabled driver. Checkout checks stock, open work, two loading bays, capacity and every queued deadline under the depot lock. It assumes one picker, 120 seconds of setup plus 45 seconds per crate, configured vehicle limits (20 slots by default) and 25% extra travel time. It considers one departure per free driver and up to 30 pending orders. Duplicate submissions with the same customer key return existing work. A capacity rejection returns 409 and a routing outage returns 503. Neither consumes stock. Legacy random-key demo accounts retain the previous stock-only behaviour.

This is a feasibility check at acceptance. [Scheduled mode](connected-operations.md) checks configured shifts and rechecks pending grocery commitments at dispatch. Actual attendance, punctuality and picker delays remain uncertain. Test with `python scripts/order_race.py` against a disposable migrated PostgreSQL database only. It creates a test organisation.

## Remaining release criteria

1. Configure depot coordinates, service boundaries, address verification, shifts, breaks, vehicle limits and actual picker availability. Validate travel against field data.
2. Connect a shop or ERP using external order IDs, SKU-level reservations, reliable webhooks, cancellation and reconciliation. Test duplicate and out-of-order events.
3. Persist trips, load confirmations and return times. Prevent dispatch from invalidating accepted commitments. Add proof of delivery, offline synchronization and customer notifications.
4. [Paginated history and a live work board](production-operations.md) are implemented. Measure contention, routing outages and queue latency at agreed peak demand. Test backup restore, tenant isolation, access controls and location retention.
5. Deploy to staging with TLS and monitoring. Rehearse rollback and compare plans against historical routes before a supervised pilot. Measure on-time completion, cost per delivery, retries and dispatcher interventions.
