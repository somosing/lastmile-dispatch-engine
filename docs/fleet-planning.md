# Multi-vehicle fleet planning

The fleet board connects shared picking, van capacity, loading bays and delivery promises. It uses a simulated clock so you can run a delivery day in a few minutes.

## Try the demo

From the repository root, start the stack with local demo credentials.

```bash
sudo docker compose -f docker-compose.yml -f compose.delivery-demo.yml up --build -d
```

Open [Fleet planning](http://127.0.0.1:8000/fleet).

1. Create a fleet board with three vans and two loading bays.
2. Load 10 sample orders, then choose **Compare plans**. The cards show each van's route and the resource schedule shows proposed bookings with a dashed border.
3. Publish the adaptive plan. This reserves each van from the start of loading until its return and each bay during loading.
4. Choose **Next departure**, then **Release due routes**. Repeat until all routes have been released. Each release opens a separate driver wave.
5. Open a driver wave and choose **Open driver route**. The driver can record arrivals and deliveries. Care can inspect the same wave and handle a failed attempt.

You can receive more orders and publish another plan. Previously published reservations remain fixed. A van can be booked again after its simulated return. The clock stops at each departure until it is released.

## How it works

| Component | Purpose |
| --- | --- |
| [Fleet planner](../src/dispatch_engine/fleet.py) | Tries assigning orders to vans and inserting them at different stops. Checks capacity, picking readiness, bay availability, completion deadlines and return before shift end. |
| [Fleet API](../src/dispatch_engine/fleet_api.py) | Stores the board and reservations. Version checks and PostgreSQL row locks protect publication and release. |
| [Driver handoff](../src/dispatch_engine/fleet_api.py) | Checks the published route with the shared dispatch evaluator and creates the existing driver and Care records. |
| [Fleet screen](../src/dispatch_engine/fleet.html) | Compares plans, shows bay and van bookings and links to released driver waves. |

Each order contains water crates weighing 15 kg each. A van holds 20 crates or 300 kg. Pickers reserve time on intake. Loading happens once per van after every order on that van has been picked. Travel uses straight-line distance multiplied by 1.35 at 25 km/h, with two minutes of service per stop. Each promise ends 120 minutes after acceptance.

The first-fit baseline considers orders in input order and appends them to the first feasible van. Deadline insertion considers urgent orders first and tries every position on each van. The adaptive policy compares both feasible plans, choosing the one with more planned orders, then lower distance, then fewer routes. This is a bounded heuristic, with one new tour per van per planning call. The planning time is measured once per publication and appears on each released wave from that plan.

## Paired experiment

```bash
python scripts/fleet_experiment.py --scenarios 100 --seed 42
```

The [recorded output](fleet-experiment.json) uses 100 synthetic backlogs, 1,838 incoming orders, three vans and two bays. Each policy starts with identical picking reservations. Intake rejected 503 orders before fleet planning.

| Policy | Planned orders | Unassigned after intake | Share of all incoming |
| --- | ---: | ---: | ---: |
| First-fit | 727 | 608 | 39.55% |
| Deadline insertion | 720 | 615 | 39.17% |
| Adaptive | 777 | 558 | 42.27% |

Adaptive planned 50 more orders than first-fit in this experiment. It can select first-fit when insertion loses. Only two scenarios were fully planned by both policies, so the recorded paired distance result has limited coverage. Planned orders are modeled feasible deliveries, and actual on-time performance still needs measurement.

## Verification

With the stack running and the Python environment activated,

```bash
pytest -q
python scripts/fleet_race.py
uv run --group browser playwright install chromium
uv run --group browser python scripts/fleet_smoke.py
```

The race check verifies that concurrent publication and release each produce one success and one stale-version conflict. The browser check follows a route into the second driver's screen.

## Boundaries

This simulation uses one depot, up to three identical vans, and a fixed travel model. Each planning call considers up to 30 unassigned accepted orders. Intake checks a direct-trip estimate before the full fleet plan. Orders left unassigned retain their stock reservation and need review. Published routes remain fixed, and the simulated vehicle return is independent of real driver events. Live traffic, breakdowns, reassignment, cancellations and automatic replanning are future increments. Demo tokens are public and intended for local use only.
