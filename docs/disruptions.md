# Recovering from a disruption at the depot

Open [Fleet planning](http://127.0.0.1:8000/fleet) with the local demo Compose stack running. Create a board with the defaults, load 10 sample orders, compare plans and publish the adaptive plan. Leave the clock at zero.

1. Choose **Van breakdown** for van 1 with 90 minutes of downtime. Preview recovery. Keeping the original groups schedules 7 orders. Replanning schedules 10 and changes the van for 6.
2. Apply recovery. The simulation blocks van 1 for 90 minutes, including for later planning requests.
3. Choose **Traffic slowdown** at 15 km/h. Preview again. The recovery plan schedules 9 orders and flags S-10 for review. Apply it, advance to the next departure and release the due routes.
4. Open a released wave to see the revised driver's stops. Orders needing review retain their stock and original deadlines and can be considered in another planning call.

## Method

The [planner](../src/dispatch_engine/fleet.py) freezes trips once loading starts. The baseline uses the original vans and stop order. It recalculates loading slots and greedily skips individual stops that would make a tour infeasible. Recovery compares keeping those feasible tours and fitting the remaining orders around them with a fresh fleet plan. It maximizes planned orders, then minimizes distance, then prefers earlier returns. These are heuristic candidates. The comparison includes the baseline as a fallback by construction.

The [API](../src/dispatch_engine/fleet_api.py) previews and applies through POST /v1/fleets/{id}/incident. The version check and board lock protect the update. A successful application saves the previous trips and the decision in the board's incident history. All times are simulated. The chosen traffic speed persists for future planning until another traffic update. Loading and released routes retain their original speed. A breakdown cannot interrupt a van in use. No real traffic, roadside transfers or GPS are involved.

## Paired simulation

Run `python scripts/incident_experiment.py` in the project environment. [Results](incident-results.json) use seed 42, three vans, two pickers, two bays and 12 generated orders per board. Orders have 2–7 crates and 0–60 minutes already elapsed. Each board receives a single disruption at time zero. Traffic reduces modeled speed from 25 to 15 km/h. A breakdown takes a randomly selected scheduled van out of service for 90 minutes.

| 100 boards per disruption | Initially scheduled | Original groups | Recovery | Left for review |
| --- | ---: | ---: | ---: | ---: |
| Traffic | 1,033 | 755 | 930 | 103 |
| Breakdown | 1,038 | 762 | 930 | 108 |

The denominator includes only orders assigned before the disruption. The result measures modeled schedule feasibility and excludes actual delivery outcomes. Each recovery considers up to 30 assigned orders waiting for loading. Earlier unassigned orders remain separate. The browser check combines both incidents on the same board. Run it with `uv run --group browser python scripts/incident_smoke.py` after installing Chromium for Playwright.
