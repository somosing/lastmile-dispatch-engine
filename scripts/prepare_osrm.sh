#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
DATA_DIR=${OSRM_DATA_DIR:-data/osrm}
mkdir -p "$DATA_DIR"
DATA_DIR=$(realpath "$DATA_DIR")
IMAGE=ghcr.io/project-osrm/osrm-backend:v5.27.1
URL=${OSM_PBF_URL:-https://download.geofabrik.de/europe/germany/nordrhein-westfalen/koeln-regbez-latest.osm.pbf}
docker_cmd=(docker)
if [[ ${DOCKER_SUDO:-0} == 1 ]]; then docker_cmd=(sudo docker); fi
if [[ ! -s "$DATA_DIR/region.osm.pbf" ]]; then
  curl -fL --retry 3 "$URL" -o "$DATA_DIR/region.osm.pbf.part"
  mv "$DATA_DIR/region.osm.pbf.part" "$DATA_DIR/region.osm.pbf"
fi
sha256sum "$DATA_DIR/region.osm.pbf" > "$DATA_DIR/source.sha256"
for command in 'osrm-extract -p /opt/car.lua /data/region.osm.pbf' 'osrm-contract /data/region.osrm'; do
  read -ra args <<< "$command"
  "${docker_cmd[@]}" run --rm --user "$(id -u):$(id -g)" -v "$DATA_DIR:/data" "$IMAGE" "${args[@]}"
done
if [[ ${1:-} != --prepare-only ]]; then
  if [[ ${OSRM_DATA_DIR:-data/osrm} != data/osrm ]]; then
    echo "Custom data prepared. Start OSRM with a matching volume override."
  else
    "${docker_cmd[@]}" compose --profile roads up -d --no-deps osrm
  fi
fi
