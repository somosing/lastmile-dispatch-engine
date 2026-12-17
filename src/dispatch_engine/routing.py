"""OSRM adapter. No silent approximate fallback or externally supplied server URL."""

from __future__ import annotations

import json
import math
import os
from dataclasses import replace
from urllib.request import urlopen

from .domain import Problem


class RoutingError(RuntimeError):
    """The configured routing provider could not produce a valid matrix."""


def road_matrix(p: Problem, *, base_url: str | None = None, timeout: float = 25.0) -> Problem:
    """Use a directed distance/duration table from a configured OSRM instance.

    Limit to 100 total locations (including depot) for bounded request size.
    OSRM must use a profile that provides both table annotations (e.g. CH car).
    Unreachable locations fail explicitly rather than inventing travel times.
    """
    points = [p.depot, *((o.lat, o.lon) for o in p.orders)]
    if len(points) > 100:
        raise RoutingError("OSRM mode supports up to 99 orders per batch")
    base_url = (base_url or os.getenv("OSRM_URL", "http://osrm:5000")).rstrip("/")
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    url = f"{base_url}/table/v1/driving/{coords}?annotations=distance,duration"
    try:
        with urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read(4_000_000))
        if not isinstance(data, dict):
            raise RoutingError("OSRM returned a non-object response")
        if data.get("code") != "Ok":
            raise RoutingError(f"OSRM returned {data.get('code', 'unknown error')}")

        def parse(key: str) -> tuple[tuple[int, ...], ...]:
            matrix = data[key]
            if len(matrix) != len(points) or any(len(row) != len(points) for row in matrix):
                raise RoutingError("Invalid OSRM matrix shape")
            if any(
                not isinstance(x, (int, float))
                or isinstance(x, bool)
                or not math.isfinite(x)
                or x < 0
                for row in matrix
                for x in row
            ):
                raise RoutingError("OSRM matrix contains unreachable or invalid locations")
            # Round travel time upward so the solver never underestimates a matrix leg.
            return tuple(tuple(math.ceil(x) for x in row) for row in matrix)

        return replace(p, travel_matrix=(parse("distances"), parse("durations")))
    except RoutingError:
        raise
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise RoutingError("OSRM table unavailable or malformed") from exc


def depot_mode():
    mode = os.getenv("DEPOT_ROUTING", "approximate")
    if mode not in ("approximate", "osrm"):
        raise RoutingError("DEPOT_ROUTING must be approximate or osrm")
    return mode


def road_legs(points, timeout=5.0):
    """Fetch one directed matrix for the small set of depot zones."""
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    base = os.getenv("OSRM_URL", "http://osrm:5000").rstrip("/")
    try:
        with urlopen(
            f"{base}/table/v1/driving/{coords}?annotations=distance,duration", timeout=timeout
        ) as response:
            data = json.loads(response.read(4_000_000))
        if data.get("code") != "Ok":
            raise RoutingError("OSRM could not route the depot zones")
        # Reject coordinates snapped too far away from the requested address.
        limit = float(os.getenv("OSRM_MAX_SNAP_METRES", "200"))
        if not math.isfinite(limit) or limit <= 0:
            raise RoutingError("Invalid road snap threshold")
        for key in ("sources", "destinations"):
            nodes = data[key]
            if len(nodes) != len(points) or any(
                type(node["distance"]) not in (int, float)
                or not math.isfinite(node["distance"])
                or not 0 <= node["distance"] <= limit
                for node in nodes
            ):
                raise RoutingError("Location too far from a routable road")
        matrices = [data[k] for k in ("distances", "durations")]
        if any(
            len(m) != len(points) or any(len(row) != len(points) for row in m) for m in matrices
        ):
            raise RoutingError("Invalid OSRM depot matrix")
        if any(
            not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x < 0
            for m in matrices
            for row in m
            for x in row
        ):
            raise RoutingError("OSRM depot matrix contains unreachable or invalid zones")
        return {
            (a, b): (math.ceil(matrices[0][i][j]), math.ceil(matrices[1][i][j]))
            for i, a in enumerate(points)
            for j, b in enumerate(points)
        }
    except RoutingError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise RoutingError("OSRM depot matrix unavailable or malformed") from exc


def depot_config(traffic_factor=1.0, points=None):
    from .retry import STOPS
    from .warehouse import DEPOT

    if not 1 <= traffic_factor <= 3:
        raise RoutingError("Traffic factor must be between 1 and 3")
    if depot_mode() == "osrm":
        matrix = road_legs(
            list(
                dict.fromkeys(
                    [
                        DEPOT,
                        *(STOPS if points is None or all(p in STOPS for p in points) else points),
                    ]
                )
            )
        )
        return {
            "leg_matrix": {
                key: (distance, math.ceil(seconds * traffic_factor))
                for key, (distance, seconds) in matrix.items()
            }
        }
    return {"speed_kmh": 25 / traffic_factor}


def road_geometry(points, timeout=5.0):
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    base = os.getenv("OSRM_URL", "http://osrm:5000").rstrip("/")
    try:
        with urlopen(
            f"{base}/route/v1/driving/{coords}?overview=full&geometries=geojson&steps=false",
            timeout=timeout,
        ) as response:
            data = json.loads(response.read(4_000_000))
        if data.get("code") != "Ok" or not data.get("routes"):
            raise RoutingError("OSRM could not return route geometry")
        coordinates = data["routes"][0]["geometry"]["coordinates"]
        if not 2 <= len(coordinates) <= 20000 or any(
            len(p) != 2
            or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in p)
            or not -180 <= p[0] <= 180
            or not -90 <= p[1] <= 90
            for p in coordinates
        ):
            raise RoutingError("Invalid OSRM route geometry")
        return [(lat, lon) for lon, lat in coordinates]
    except RoutingError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise RoutingError("OSRM route geometry unavailable or malformed") from exc
