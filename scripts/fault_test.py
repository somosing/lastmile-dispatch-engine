"""Destructive to service availability, not data: run only on a dedicated local stack.

Uses the real configured lease (120 seconds). Restarts the killed services in finally.
"""
import argparse
import json
import subprocess
import time
from pathlib import Path
from client import ready, payload, submit, wait_for, verify, call, PATH


def compose(*args):
    subprocess.run(['docker','compose',*args],check=True)


def broker_outage():
    body=payload(25,750); start=time.monotonic()
    compose('stop','redis')
    try:
        accepted=submit(body)
        assert accepted['status']=='QUEUED'
        time.sleep(3)
        assert call(PATH+'/'+accepted['id'])['status']=='QUEUED'
    finally:
        compose('up','-d','--no-deps','redis')
    done=wait_for(accepted['id'],timeout=120); verify(body,done)
    assert done['attempts']==1
    return {'case':'broker unavailable during submission','batch_id':done['id'],'attempts':done['attempts'],'recovery_seconds':round(time.monotonic()-start,3),'status':done['status']}


def worker_crash():
    body=payload(150,15000,strategy='ortools',seed=77)
    accepted=submit(body)
    claimed=wait_for(accepted['id'],'RUNNING',timeout=40,interval=.1)
    assert claimed['attempts']==1
    start=time.monotonic()
    try:
        compose('kill','-s','SIGKILL','worker')
    finally:
        compose('up','-d','--no-deps','worker')
    done=wait_for(accepted['id'],timeout=200); verify(body,done)
    assert done['attempts']==2, f'Expected expired claim and one recovery: {done}'
    # Replay the same task against the real DB and verify it is a no-op.
    compose('exec','-T','worker','python','-c','import sys; from dispatch_engine.worker import _solve; _solve(sys.argv[1])',done['id'])
    time.sleep(1)
    final=call(PATH+'/'+done['id'])
    assert final['result']==done['result'] and final['attempts']==done['attempts']
    return {'case':'worker SIGKILL during active optimization','batch_id':done['id'],'attempts':done['attempts'],'recovery_seconds':round(time.monotonic()-start,3),'status':done['status']}


def main():
    p=argparse.ArgumentParser(); p.add_argument('--confirm-local',action='store_true'); p.add_argument('--output',type=Path,default=Path('benchmarks/results/faults.json')); args=p.parse_args()
    if not args.confirm_local: p.error('Use --confirm-local only on a dedicated development stack; Redis and workers will be interrupted.')
    ready()
    rows=[broker_outage(),worker_crash()]
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(json.dumps(rows,indent=2)+'\n')
    print(json.dumps(rows,indent=2)); print('PASS: durable broker-outage and worker-crash recovery')

if __name__=='__main__': main()
