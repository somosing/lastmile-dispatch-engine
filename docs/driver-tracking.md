# Mobile driver workspace and location sharing

Open [Driver app](http://127.0.0.1:8000/driver) in a browser. Sign in with an individual driver account or choose **Use demo key** for a seeded depot. Drivers see their own stops in planned order and can confirm a delivery or report an absent customer. Use the role console for Care and warehouse decisions.

## Try the tracking flow

1. Create a seeded depot using the [workspace guide](operations-workspace.md) and open its driver and dispatcher tabs.
2. Sign in to the driver app with an account that has an active assignment.
3. Choose **Share location** while safely parked. Grant the browser permission.
4. Sign in to [Operations](http://127.0.0.1:8000/ops) as dispatch. The route view shows the latest reported position when it falls within the schematic map. The list also shows its time and accuracy.
5. Choose **Stop sharing**. Dispatch loses the position on the next refresh. Completing the driver's final open stop also deletes it.

A phone browser generally requires HTTPS for geolocation. Loopback on the local computer works for testing. A phone opening the computer's plain HTTP LAN address will usually be denied location access. Use a properly secured test deployment with HTTPS and access controls before testing on a phone.

## Data handling

The server accepts coordinates only from a driver with an active assignment. It stores one latest position per driver and depot. Only the dispatcher overview returns positions. Customers receive ETAs without GPS coordinates. The driver explicitly starts sharing, and the app attempts to delete the position on stop or page exit. A network failure can prevent deletion.

A position is marked stale after two minutes and disappears from the overview after ten minutes. Writes remove positions older than one hour. If no writes occur, schedule the following command at least hourly to remove expired rows.

```bash
sudo docker compose exec -T api python -m dispatch_engine.tracking
```

This browser implementation works while the page is open and the device allows location access. It cannot guarantee background updates. A stationary device may also stop emitting changes. The current planner uses synthetic zones and travel estimates. GPS is informational and does not change routes or verify deliveries. The map is schematic by default. Optional [OSRM road geometry](forecast-and-roads.md) can be loaded for a selected planned route. A production rollout needs a privacy review, clear worker policies, secure hosting, retention enforcement and a mobile background tracking design.
