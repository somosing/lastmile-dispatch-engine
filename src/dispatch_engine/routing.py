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
        raise RoutingError('OSRM mode supports up to 99 orders per batch')
    base_url = (base_url or os.getenv('OSRM_URL', 'http://osrm:5000')).rstrip('/')
    coords = ';'.join(f'{lon:.6f},{lat:.6f}' for lat, lon in points)
    url = f'{base_url}/table/v1/driving/{coords}?annotations=distance,duration'
    try:
        with urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read(4_000_000))
        if not isinstance(data, dict):
            raise RoutingError('OSRM returned a non-object response')
        if data.get('code') != 'Ok':
            raise RoutingError(f"OSRM returned {data.get('code', 'unknown error')}")
        def parse(key: str) -> tuple[tuple[int, ...], ...]:
            matrix = data[key]
            if len(matrix) != len(points) or any(len(row) != len(points) for row in matrix):
                raise RoutingError('Invalid OSRM matrix shape')
            if any(not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x < 0 for row in matrix for x in row):
                raise RoutingError('OSRM matrix contains unreachable or invalid locations')
            # Round travel time upward so the solver never underestimates a matrix leg.
            return tuple(tuple(math.ceil(x) for x in row) for row in matrix)
        return replace(p, travel_matrix=(parse('distances'), parse('durations')))
    except RoutingError:
        raise
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise RoutingError('OSRM table unavailable or malformed') from exc
