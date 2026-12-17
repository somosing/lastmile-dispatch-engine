"""Shared HTTP client for the release acceptance scripts (standard library only)."""
import json
import os
import time
import urllib.error
import urllib.request
import uuid

BASE = os.getenv('API_URL', 'http://127.0.0.1:8000').rstrip('/')
PATH = '/v1/dispatch/batches'


def call(path, body=None, key=None):
    headers = {'Content-Type': 'application/json'}
    if path.startswith('/v1/dispatch/') and os.getenv('DISPATCH_SERVICE_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['DISPATCH_SERVICE_TOKEN']
    if key is not None:
        headers['Idempotency-Key'] = key
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def ready(timeout=90):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        try:
            if call('/health/ready')['status'] == 'ready':
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError('API not ready')


def payload(n=20, budget_ms=750, strategy='adaptive', routing='approximate', seed=0):
    import random
    rng = random.Random(seed)
    return dict(depot=[50.94, 6.96], strategy=strategy, routing=routing, budget_ms=budget_ms,
                orders=[dict(id=str(i), lat=50.94+rng.uniform(-.035,.035),lon=6.96+rng.uniform(-.035,.035),grams=10000,crates=2,deadline=7200) for i in range(n)],
                vehicles=[dict(id=f'v{i}',grams=600000,crates=60) for i in range(max(2,(n+14)//15))])


def submit(body, key=None):
    return call(PATH, body, key or str(uuid.uuid4()))


def wait_for(batch_id, wanted='COMPLETED', timeout=200, interval=.25):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        b = call(f'{PATH}/{batch_id}')
        if b['status'] == wanted:
            return b
        if b['status'] in {'FAILED', 'COMPLETED'}:
            raise AssertionError(f'Expected {wanted}: {b}')
        time.sleep(interval)
    raise TimeoutError(f'{batch_id}: did not reach {wanted}')


def verify(body, batch):
    r = batch['result']
    ids = [s['order_id'] for route in r['routes'] for s in route['stops']] + r['dropped']
    assert len(ids) == len(set(ids)) and set(ids) == {o['id'] for o in body['orders']}, 'order partition'
    assert 0 <= r['sla_ratio'] <= 1 and r['dropped_count'] == len(r['dropped'])
    assert r['distance_m'] >= 0 and r['wall_ms'] >= 0
    if body.get('routing','approximate')=='approximate':
        from dispatch_engine.domain import Route, Stop, evaluate
        from dispatch_engine.schemas import BatchInput
        problem=BatchInput.model_validate(body).problem()
        routes=tuple(Route(v['vehicle_id'],tuple(Stop(s['order_id'],s['arrival']) for s in v['stops'])) for v in r['routes'])
        checked=evaluate(problem,routes,tuple(r['dropped']))
        assert (checked.distance_m,checked.late_seconds,checked.objective,checked.sla_ratio)==(r['distance_m'],r['late_seconds'],r['objective'],r['sla_ratio'])
    return r
