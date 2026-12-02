#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/osrm
IMAGE=ghcr.io/project-osrm/osrm-backend:v5.27.1
URL=${OSM_PBF_URL:-https://download.geofabrik.de/europe/germany/nordrhein-westfalen/koeln-regbez-latest.osm.pbf}
if [[ ! -s data/osrm/region.osm.pbf ]]; then
  curl -fL --retry 3 "$URL" -o data/osrm/region.osm.pbf.part
  mv data/osrm/region.osm.pbf.part data/osrm/region.osm.pbf
fi
sha256sum data/osrm/region.osm.pbf > data/osrm/source.sha256
for command in 'osrm-extract -p /opt/car.lua /data/region.osm.pbf' 'osrm-contract /data/region.osrm'; do
  # Commands are fixed strings controlled by this script.
  read -ra args <<< "$command"
  docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/data/osrm:/data" "$IMAGE" "${args[@]}"
done
docker compose --profile roads up -d --no-deps osrm
