"""Test a real local OSRM-backed dispatch and independently verify its matrix KPIs."""
import json
import os
import time
from pathlib import Path
from dispatch_engine.domain import Route,Stop,evaluate
from dispatch_engine.routing import road_matrix, RoutingError
from dispatch_engine.schemas import BatchInput
from client import ready, payload, submit, wait_for, verify

ready()
body=payload(25,2000,routing='osrm',seed=10)
p=BatchInput.model_validate(body).problem()
for _ in range(30):
    try:
        p=road_matrix(p,base_url=os.getenv('OSRM_TEST_URL','http://127.0.0.1:5000'),timeout=5)
        break
    except RoutingError:
        time.sleep(2)
else:
    raise RuntimeError('Local OSRM did not provide the requested road table')
done=wait_for(submit(body)['id'],timeout=150)
r=verify(body,done)
assert r['routing']=='osrm' and r['matrix_ms']>=0
assert r['distance_m']>0
routes=tuple(Route(v['vehicle_id'],tuple(Stop(s['order_id'],s['arrival']) for s in v['stops'])) for v in r['routes'])
check=evaluate(p,routes,tuple(r['dropped']))
assert (check.distance_m,check.late_seconds,check.objective,check.sla_ratio)==(r['distance_m'],r['late_seconds'],r['objective'],r['sla_ratio'])
evidence={k:v for k,v in r.items() if k not in ('routes','dropped')}
evidence['batch_id']=done['id']
source=Path('data/osrm/source.sha256')
if source.exists(): evidence['osm_pbf_sha256']=source.read_text().split()[0]
out=Path('benchmarks/results/road.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2)+'\n')
print(json.dumps(evidence,indent=2))
print('PASS: real OSRM road-network matrix and distributed optimization')
