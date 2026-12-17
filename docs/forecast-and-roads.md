# Demand planning and road routing

## Forecasts

Sign in to [Operations](http://127.0.0.1:8000/ops) and select **Forecast**. Adjust orders per van-hour and run the sample. Upload a CSV of hourly aggregate counts to evaluate another history. The file is processed in memory for the request and is not stored.

The CSV starts with `timestamp,orders`. Include 21–90 days of consecutive hourly observations with timezone offsets, for example `2026-11-01T08:00:00+01:00,7`. Include zero-count hours. Do not upload customer records.

The model weights up to four previous matching Berlin weekdays and hours. A rolling one-hour backtest covers the last seven days. It compares mean absolute error against the count 24 hours earlier. The displayed range uses the 90th percentile of absolute backtest errors as a symmetric radius. It has no guaranteed future coverage. Van estimates divide the upper bound by the assumed orders per van-hour and round up. Actual staffing also needs shifts, loading, geography and breaks.

Reproduce the seed-42 comparison with the following command in the Python environment.

```bash
python scripts/forecast_experiment.py --seed 42 --rate 4
```

On the synthetic sample, the model's MAE is 1.418 orders per hour and the previous-day baseline is 1.762 over 168 hours. Results depend on the generated demand pattern. Validate with held-out depot totals before making staffing decisions.

## Road routing

The default depot uses estimated straight-line distances. To use a local OSRM service for the Münster demo zones, prepare a separate NRW graph. This download is large and preprocessing needs substantial disk, RAM and CPU. The earlier Cologne graph does not cover the Münster zones. Existing graph files are reused, so use the dedicated directory below.

```bash
OSRM_DATA_DIR=data/osrm-depot \
OSM_PBF_URL=https://download.geofabrik.de/europe/germany/nordrhein-westfalen/nordrhein-westfalen-latest.osm.pbf \
DOCKER_SUDO=1 bash scripts/prepare_osrm.sh --prepare-only

sudo docker compose --profile roads \
  -f docker-compose.yml -f compose.delivery-demo.yml -f compose.roads.yml \
  up --build -d
```

Omit `DOCKER_SUDO=1` and `sudo` if your Docker account already has access. Geofabrik provides the [NRW extract](https://download.geofabrik.de/europe/germany/nordrhein-westfalen/index.html). OpenStreetMap data is available under the ODbL. Keep the required attribution in any deployment.

The planner uses directed OSRM distance and duration tables. A missing or unreachable matrix returns an error. It never silently switches to the approximation. Select a driver in the route map and choose **Load road route** to request the planned geometry. The route starts at the latest eligible GPS fix or the depot and follows assigned stops. It is not a GPS trace.

The dispatcher's traffic scenario multiplies estimated travel times by 1–3. This is a manual sensitivity assumption. OSRM uses its prepared graph and profile. There is no live traffic feed. Published routes retain their scenario for a Care retry. Use Replan from GPS to apply a new factor to eligible active stops.

Road adapter tests use controlled OSRM responses. A full NRW graph was not built in the development environment. Validate the graph, resource requirements and actual routes locally before using road mode.
