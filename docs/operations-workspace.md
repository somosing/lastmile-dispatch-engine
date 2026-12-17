# Dispatcher workspace

The React and TypeScript workspace presents one depot's order queue, planned routes, warehouse workload, vehicle capacity and delivery exceptions. The role console remains available for customers, drivers, warehouse staff and Care.

## Run locally

From the repository root, build and start the existing Compose stack.

```bash
sudo docker compose -f docker-compose.yml -f compose.delivery-demo.yml up --build -d
sudo docker compose exec api python -m dispatch_engine.demo_depot --seed
```

The second command creates a new, isolated depot with synthetic orders. Keep the printed keys private. Open [Operations](http://127.0.0.1:8000/ops), choose **Use demo key** and sign in with the new dispatch key. Open [Role console](http://127.0.0.1:8000/console) in another tab to use the other keys. Each seed creates a separate depot. Existing orders are preserved.

Select a route marker or priority order to inspect its timeline. Filter routes by driver, zoom the map, review warehouse orders and run **Plan & assign**. Updates from other role tabs appear within five seconds. The map shows straight segments between synthetic zones and planned stop order. It can display [voluntary driver position reports](driver-tracking.md). Optional [OSRM road geometry and traffic scenarios](forecast-and-roads.md) are available after graph setup. All times are shown in Berlin time.

## Development

The compiled workspace is included in the Python package so Docker and Python users need no Node installation for normal use. To change the frontend, install Node 22 and run the following.

```bash
cd frontend
npm ci
npm run build
```

Commit both the source and the generated `src/dispatch_engine/ops_dist` files. CI checks the build and exercises the workspace against PostgreSQL using Chromium. The dispatcher overview requires a dispatch credential. The browser keeps it in memory until sign-out or refresh. Demo keys and loopback Compose settings are for local use.

## Scope

Order data comes from the existing depot API. The on-time percentage uses delivered orders and recorded completion times. The priority queue includes Care exceptions and orders within 15 minutes of the deadline, taking planned arrival plus two minutes of service into account. Vehicle workload shows crates on open stops, including exceptions. The dashboard cannot verify a driver's location or physical delivery. Individual accounts are available through [organisation access](organisation-access.md). A real deployment still needs secure hosting, privacy controls, live integrations and operational validation.
