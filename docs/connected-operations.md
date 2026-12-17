# Connected operations • schema 0012

This branch connects a single Münster depot to its customers, warehouse, dispatchers, drivers and Care team. Use fictional addresses, payment amounts and seller records during evaluation. No live payment provider, retailer catalogue or public geocoder is contacted.

## Upgrade the existing local markt project

For a running standard Compose project named markt on version 0011 or 0012, pause user activity and run the following from the repository. The script assumes the standard database and project, Docker via sudo and space for a second database. It builds the services, writes a private PostgreSQL dump under ~/.local/share/lastmile/backups, restores into a uniquely named temporary database, checks schema and order access, removes the temporary database and brings up the new stack. Keep the dump protected, encrypted at rest and outside Git. A local backup on the same laptop does not protect against disk loss. No volume removal or automatic rollback occurs. If using a custom Compose override, retain that configuration and perform these steps manually.

```bash
git fetch origin
git switch --track origin/feature/connected-operations
uv sync --locked
bash scripts/upgrade_markt.sh
```

Open [Operations](http://127.0.0.1:8000/ops). Do not reseed existing accounts or catalogues. For a fresh install use [grocery setup](groceries.md). If administrator creation previously failed, create the administrator with a private 12–128 character password before importing. A project on schema 0009 or earlier needs the [0010 maintenance procedure](production-readiness.md). Migration 0012 adds two tables and leaves existing orders intact. Only new grocery orders require cash settlement. Older grocery orders still need warehouse verification before packing.

## One order across the team

1. Admin opens **Organisation**. Add a driver, warehouse worker, customer and Care agent if missing. Schedule the driver with vehicle MS-01, 12 slots and 180 kg payload, starting now and ending in four hours. Enable the active-shift checkbox. The browser displays local times and the API stores timestamps with offsets. Add the illustrative line below, turn on listed addresses only and save. Use an empty queue before switching scheduling mode. Additional non-overlapping shifts can be added while scheduled orders are active.
2. Customer opens [Markt](http://127.0.0.1:8000/shop), orders W01 once and B01 twice for Testweg 4, 48143. The gross order is €12.27 including €3.30 deposit. A conflicting shift or unavailable address stops checkout and leaves inventory unchanged.
3. Warehouse opens [Console](http://127.0.0.1:8000/console) with email login, starts picking, verifies W01, B01, B01 and confirms packing. Use [internal Code 39 labels](groceries.md#warehouse-verification) or type the codes.
4. Dispatch chooses **Plan & assign**. The assigned [driver](http://127.0.0.1:8000/driver) can open the pinned coordinate in a compatible maps app. Optionally share a position from a secure browser while parked. Dispatch can select a traffic factor and **Replan from GPS**. A fix must be local, no older than 120 seconds and accurate to 100 m or better. The next stop stays fixed. The planner compares keeping the order with moving one later stop, preserving availability windows, deadlines and return before shift end.
5. On absence, address and pin disappear from the driver response. Care can authorize a retry, wait 15 minutes or request a return. A retry uses recent GPS when available, otherwise the last reported stop. An undelivered return goes into inspection hold without cash collection.
6. On success, the driver enters one complete W01 empty pack, collects €8.97 and confirms once. The server recomputes the credit and amount in cents. The customer can print a receipt or save it as PDF. Empty packs are credited up to the delivered quantity of the same SKU. The system does not add empties to saleable inventory.
7. At the depot, warehouse selects **Count cash & empties**, enters 8.97 and one W01 pack. Each delivered cash order requires a handover before the driver and vehicle are free. The dashboard compares the count with expected cash and empties. Variances stay visible. Resolve them externally pending a supervised adjustment workflow.

```text
48143;Testweg 4;51.962;7.631
```

## Operating limits

- Addresses use a private directory of up to 5,000 rows per depot. Street matching normalizes whitespace and case. Coordinates are operator inputs within a Münster bounding box. Validate them before importing. With listed-only mode off, unmatched addresses use one of five zone centres. Existing orders retain their checkout coordinates. Street text and coordinates remain stored in the database.
- Default travel is approximate. For [local OSRM](forecast-and-roads.md), prepare the NRW graph then start the project with `sudo docker compose -p markt --profile roads -f docker-compose.yml -f compose.roads.yml up -d --wait`. Confirm road mode and a sample route. OSRM failures do not silently fall back. The map is schematic and traffic factors are manual. GPS is opt-in. The browser needs HTTPS outside localhost.
- Scheduled mode supports six active drivers, one van per driver per shift, two bays, one modeled picker and one wave of up to 30 orders. Slot and weight limits use estimated pack data. Without schedules, each enabled driver defaults to 20 slots, 400 kg and a three-hour planning horizon. Existing commitments are checked before releasing a partial grocery wave. The heuristic can reject a feasible plan. The 120-minute target is a feasibility check, never a guarantee.
- **Invoice drafts** are opt-in. Enter issuer, tax reference, deposit rate and one SKU=rate line per product in basis points. Missing rates block checkout with drafts enabled. Rates are frozen at checkout. Tax is rounded half up per gross rate group after return credit. The printed document is for review. No tax certification, fiscal signing, electronic invoice transmission, card charge, online refund or accounting export is included.
- Keep this deployment local. The managed profile restricts legacy access and requires managed credentials. Validation responses omit submitted private values. The test stack does not establish production security. Before commercial rollout validate access and retention, TLS, backups, tenant load, real hardware, field routing, payment compliance, cold chain, shift breaks, audit and monitoring.

## Evidence and reproduction

```bash
uv run pytest -q
uv run python scripts/shift_experiment.py
```

[Measured results](shift-results.json) cover 100 paired synthetic waves of 12 packed orders. The same three vans are shuffled per seed. They carry 8, 14 and 20 slots, 95, 180 and 280 kg, with 40, 60 and 120 minutes remaining. Both runs use the same insertion heuristic, estimated travel and two loading bays. The slot-only baseline assumes interchangeable 20-slot vans and three hours. A separate check counts a whole route invalid if its actual slot, payload or return-time bound fails.

| Planner | Planned orders | Routes | Invalid routes | Orders on valid routes |
| --- | ---: | ---: | ---: | ---: |
| Uniform slot-only baseline | 1,200 | 209 | 122 | 440 |
| Configured fleet | 1,185 | 278 | 0 | 1,185 |

The constrained planner leaves 15 orders unassigned and uses 69 more routes. This is a deliberately heterogeneous stress test. It measures modeled feasibility, not actual delivery success, cost savings or retailer performance. The browser check in [grocery setup](groceries.md) uses a separate mixed basket with one oats pack, simulated GPS and a €7.98 settlement. Run only on a disposable database.
