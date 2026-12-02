"""Integer units: metres, seconds, grams and whole crates."""
from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt

@dataclass(frozen=True)
class Order:
    id: str
    lat: float
    lon: float
    grams: int
    crates: int
    earliest: int = 0
    deadline: int = 7200
    service: int = 120

@dataclass(frozen=True)
class Vehicle:
    id: str
    grams: int
    crates: int
    shift_end: int = 10800

@dataclass(frozen=True)
class Problem:
    depot: tuple[float, float]
    orders: tuple[Order, ...]
    vehicles: tuple[Vehicle, ...]
    speed_kmh: float = 25
    road_factor: float = 1.35
    late_cost: int = 10
    drop_cost: int = 100000

    def __post_init__(self):
        if not self.vehicles or self.speed_kmh <= 0 or self.road_factor < 1:
            raise ValueError('invalid fleet or travel model')
        if self.late_cost < 0 or self.drop_cost <= 0:
            raise ValueError('invalid penalties')
        if len({o.id for o in self.orders}) != len(self.orders) or len({v.id for v in self.vehicles}) != len(self.vehicles):
            raise ValueError('duplicate IDs')
        for lat, lon in [self.depot, *((o.lat,o.lon) for o in self.orders)]:
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError('invalid coordinates')
        for o in self.orders:
            if min(o.grams,o.crates,o.earliest,o.service) < 0 or o.deadline < o.earliest:
                raise ValueError('invalid order')
        for v in self.vehicles:
            if min(v.grams,v.crates,v.shift_end) <= 0:
                raise ValueError('invalid vehicle')

@dataclass(frozen=True)
class Stop:
    order_id: str
    arrival: int

@dataclass(frozen=True)
class Route:
    vehicle_id: str
    stops: tuple[Stop, ...]

@dataclass(frozen=True)
class Result:
    routes: tuple[Route, ...]
    dropped: tuple[str, ...]
    distance_m: int
    late_seconds: int
    objective: int
    sla_ratio: float


def matrices(p: Problem):
    points = [p.depot, *((o.lat,o.lon) for o in p.orders)]
    def distance(a,b):
        x,y = map(radians,a); u,v = map(radians,b)
        h = sin((u-x)/2)**2 + cos(x)*cos(u)*sin((v-y)/2)**2
        return round(12742000 * asin(sqrt(min(1,h))) * p.road_factor)
    d = [[distance(a,b) for b in points] for a in points]
    t = [[round(m*3.6/p.speed_kmh) for m in row] for row in d]
    return d,t


def evaluate(p: Problem, routes: tuple[Route,...], dropped: tuple[str,...]) -> Result:
    """Independent feasibility checker and shared objective for every solver."""
    d,t = matrices(p)
    orders = {o.id:(i,o) for i,o in enumerate(p.orders,1)}
    vehicles = {v.id:v for v in p.vehicles}
    seen=set(); used=set(); distance=late=on_time=0
    for route in routes:
        v=vehicles[route.vehicle_id]
        if v.id in used: raise ValueError('duplicate vehicle')
        used.add(v.id)
        prev=clock=grams=crates=0
        for stop in route.stops:
            i,o=orders[stop.order_id]
            if o.id in seen: raise ValueError('duplicate order')
            seen.add(o.id)
            if stop.arrival < max(o.earliest,clock+t[prev][i]): raise ValueError('invalid arrival')
            grams+=o.grams; crates+=o.crates
            distance+=d[prev][i]; late+=max(0,stop.arrival-o.deadline)
            on_time+=int(stop.arrival<=o.deadline)
            clock=stop.arrival+o.service; prev=i
        if grams>v.grams or crates>v.crates or clock+t[prev][0]>v.shift_end:
            raise ValueError('hard constraint violated')
        distance+=d[prev][0]
    if len(set(dropped))!=len(dropped) or seen.intersection(dropped) or seen.union(dropped)!=set(orders):
        raise ValueError('invalid order partition')
    return Result(routes,dropped,distance,late,distance+late*p.late_cost+len(dropped)*p.drop_cost,on_time/len(orders) if orders else 1.0)
