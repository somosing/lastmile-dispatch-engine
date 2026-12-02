"""Concurrent submissions and polling against real infrastructure; JSON evidence."""
import argparse
import concurrent.futures as cf
import json
import math
import time
import urllib.error
import uuid
from pathlib import Path
from client import ready, payload, submit, wait_for, verify


def percentiles(values):
    v = sorted(values)
    return {f'p{p}_ms': round(v[max(0, math.ceil(len(v)*p/100)-1)], 3) for p in (50,95,99)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--batches', type=int, default=30)
    p.add_argument('--clients', type=int, default=12)
    p.add_argument('--orders', type=int, default=30)
    p.add_argument('--budget-ms', type=int, default=500)
    p.add_argument('--output', type=Path, default=Path('benchmarks/results/load.json'))
    args = p.parse_args()
    if min(args.batches,args.clients,args.orders,args.budget_ms)<1:
        p.error('positive arguments required')
    ready()
    # Concurrent identical-key test: one logical batch and a conflict for a changed payload.
    key = str(uuid.uuid4()); body = payload(args.orders,args.budget_ms)
    with cf.ThreadPoolExecutor(max_workers=args.clients) as pool:
        duplicates = list(pool.map(lambda _: submit(body,key), range(args.clients)))
    assert len({b['id'] for b in duplicates}) == 1, 'duplicate batches'
    try:
        submit({**body,'late_cost':123},key)
    except urllib.error.HTTPError as e:
        assert e.code == 409, e
    else:
        raise AssertionError('Expected conflict')
    completed = wait_for(duplicates[0]['id']); verify(body,completed)
    assert completed['attempts'] == 1, completed
    def scenario(i):
        body = payload(args.orders,args.budget_ms,seed=i+1)
        start = time.perf_counter(); accepted = submit(body)
        submit_ms = (time.perf_counter()-start)*1000
        done = wait_for(accepted['id']); verify(body,done)
        assert done['attempts']==1, done
        return {'id':done['id'],'submit_ms':submit_ms,'completion_ms':(time.perf_counter()-start)*1000,'solver_ms':done['result']['wall_ms']}
    start=time.perf_counter()
    with cf.ThreadPoolExecutor(max_workers=args.clients) as pool:
        rows=list(pool.map(scenario,range(args.batches)))
    elapsed=time.perf_counter()-start
    assert len({r['id'] for r in rows})==args.batches
    report={'scope':'synthetic local workload, polling-inclusive completion latency','batches':args.batches,'clients':args.clients,'orders_per_batch':args.orders,'search_budget_ms':args.budget_ms,'successes':len(rows),'elapsed_seconds':round(elapsed,3),'completed_batches_per_second':round(len(rows)/elapsed,3),'concurrent_same_key_requests':args.clients,'same_key_unique_batches':1,'submission':percentiles([r['submit_ms'] for r in rows]),'completion':percentiles([r['completion_ms'] for r in rows]),'solver':percentiles([r['solver_ms'] for r in rows]),'samples':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='samples'},indent=2)); print('PASS: load and concurrent idempotency')

if __name__=='__main__': main()
