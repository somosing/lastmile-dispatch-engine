"""Evaluate insertion of one failed stop into its original vehicle's remaining route."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from math import asin, ceil, cos, radians, sin, sqrt
import os
from urllib.request import urlopen


@dataclass(frozen=True)
class RecoveryStop:
    ref: str
    lat: float
    lon: float
    earliest: datetime
    deadline: datetime
    service_seconds: int


def distance_m(a: tuple[float, float], b: tuple[float, float], factor: float) -> int:
    lat1, lon1 = map(radians, a)
    lat2, lon2 = map(radians, b)
    h = sin((lat2-lat1)/2)**2 + cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
    return round(12742000 * asin(sqrt(min(1, h))) * factor)


class TravelUnavailable(RuntimeError):
    pass


def road_travel(points: list[tuple[float, float]]):
    """Fetch one directed OSRM table for all insertion candidates."""
    if len(points) > 100:
        raise TravelUnavailable("Road recovery supports at most 100 locations")
    base = os.getenv("OSRM_URL", "http://osrm:5000").rstrip("/")
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    try:
        with urlopen(f"{base}/table/v1/driving/{coords}?annotations=distance,duration", timeout=25) as response:
            data = json.loads(response.read(4_000_000))
        if not isinstance(data, dict) or data.get("code") != "Ok":
            raise ValueError("OSRM returned an error")
        distances, durations = data["distances"], data["durations"]
        if any(len(matrix) != len(points) or any(len(row) != len(points) for row in matrix)
               for matrix in (distances, durations)):
            raise ValueError("Invalid table dimensions")
        legs = {}
        for i, a in enumerate(points):
            for j, b in enumerate(points):
                d, t = distances[i][j], durations[i][j]
                if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0
                           for x in (d, t)):
                    raise ValueError("Unreachable location")
                legs[a, b] = (ceil(d), ceil(t))
        return lambda a, b: legs[a, b]
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        raise TravelUnavailable("OSRM table unavailable or invalid") from exc


def evaluate_sequence(stops: list[RecoveryStop], position: tuple[float, float],
                      depot: tuple[float, float], start: datetime, shift_end: datetime,
                      speed_kmh: float, road_factor: float, travel=None) -> dict:
    """Use a fixed travel model and check completion deadlines and return time."""
    if speed_kmh <= 0 or road_factor < 1:
        raise ValueError("Invalid travel model")
    if travel is None:
        def travel(a, b):
            d = distance_m(a, b, road_factor)
            return d, ceil(d * 3.6 / speed_kmh)
    clock, point, distance = start, position, 0
    schedule, violations = [], []
    for stop in stops:
        next_point = (stop.lat, stop.lon)
        leg, travel_seconds = travel(point, next_point)
        distance += leg
        arrival = max(clock + timedelta(seconds=travel_seconds), stop.earliest)
        completion = arrival + timedelta(seconds=stop.service_seconds)
        slack = int((stop.deadline - completion).total_seconds())
        if completion > stop.deadline:
            violations.append(stop.ref)
        schedule.append({"order_ref": stop.ref, "arrival_at": arrival,
                         "completion_at": completion, "slack_seconds": slack})
        clock, point = completion, next_point
    leg, travel_seconds = travel(point, depot)
    distance += leg
    returned = clock + timedelta(seconds=travel_seconds)
    shift_violation = returned > shift_end
    return {"feasible": not violations and not shift_violation, "distance_m": distance,
            "return_at": returned, "late_orders": violations,
            "shift_violation": shift_violation, "schedule": schedule}


def recovery_options(remaining: list[RecoveryStop], failed: RecoveryStop,
                     position: tuple[float, float], depot: tuple[float, float],
                     start: datetime, shift_end: datetime, speed_kmh: float,
                     road_factor: float, travel=None) -> dict:
    """Try every insertion while preserving the other stops and vehicle custody."""
    candidates = []
    baseline = None
    for index in range(len(remaining) + 1):
        sequence = remaining[:index] + [failed] + remaining[index:]
        plan = evaluate_sequence(sequence, position, depot, start, shift_end, speed_kmh, road_factor, travel)
        if index == len(remaining):
            baseline = plan
        if plan["feasible"]:
            candidates.append((plan["distance_m"], plan["return_at"], index, plan))
    candidates.sort(key=lambda candidate: candidate[:3])
    return {"append_baseline": baseline, "feasible_insertions": len(candidates),
            "recommended": candidates[0][3] if candidates else None}
