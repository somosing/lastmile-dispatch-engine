# Can we keep a two-hour promise when a van is unavailable?

Across 30 matched synthetic shifts, adaptive insertion scheduled 288 more orders under disruption. It still left 378 unscheduled. A dispatcher should test extra capacity or restrict checkout before promising those slots.

| Scenario | Sequential | Adaptive | Modelled cost per scheduled order |
|---|---:|---:|---:|
| Normal | 3,131 / 3,300 | 3,300 / 3,300 | €10.35 → €9.65 |
| Travel times ×1.4 and one van unavailable for 90 minutes | 2,634 / 3,300 | 2,922 / 3,300 | €12.06 → €10.85 |

[Raw results](field-results.json) include paired daily counts. Reproduce in a clean checkout with a new export filename.

```bash
uv run python -m dispatch_engine.scenarios --days 30 --orders 110 --seed 42 --export baskets.jsonl
```

The generator uses the 48-product catalogue, packaging weights, deposits and separate packing groups. It samples eight hourly demand bands and five Münster zone centres. Times are seconds from shift start. The simulation uses 600 aggregate stock slots, three vans, two pickers, two bays and a ten-hour shift. Every ten minutes adaptive planning compares append-only and insertion plans, preferring more orders and then less distance. Both planners know the outage in advance. The model charges €20 per van-hour, €18 per picker-hour and €0.35/km. These are assumptions. Coverage counts feasible scheduled completions within 120 minutes. Actual delivery outcomes, per-SKU shortages, individual addresses and unexpected delays require separate validation.

For road mode prepare the [NRW graph](forecast-and-roads.md#road-routing), then use the same Compose project throughout.

```bash
sudo docker compose -p markt --profile roads -f docker-compose.yml -f compose.roads.yml up -d --build
sudo docker compose -p markt exec -T api python -m dispatch_engine.scenarios
```

Check the output routing field for osrm. Road matrix requests reject missing snap distances or distances above OSRM_MAX_SNAP_METRES (default 200). Verify coordinates manually. Snapping cannot confirm the customer's entrance. The checked-in run uses approximate travel.

## Driver recovery

Use HTTPS or localhost and one tab on a managed device. Sign in online at /driver. A delivery or absence is saved before transmission. Reconnection retries the same command. Matching replays return current state without recording cash twice. Server receipt time determines the delivery timestamp. Review version conflicts and stops older than 30 minutes with dispatch before clearing. Check cash against the receipt before any further collection.

Only one pending stop is supported. A fresh login needs connectivity. The browser stores order reference, action, version, time, command ID and any cash and empty-pack details in plain local storage until acknowledged or manually cleared. Sign-out preserves unsynced work. Device users with storage access can read it. Use dedicated devices and reconcile before wiping. The organisation driver can revoke all sessions from the driver screen. Rotate previously exposed demo keys separately.

Run the queue tests with `cd frontend && npm ci && node outbox.test.mjs`. The browser test in scripts/paged_smoke.py uses temporary data.
