"""Verify Jaeger received spans from API, relay and worker in one trace."""
import json
import os
import time
import urllib.request
from urllib.parse import urlencode
from pathlib import Path
from client import ready, payload, submit, wait_for

ready()
batch=wait_for(submit(payload(10,700))['id'])
base=os.getenv('JAEGER_URL','http://127.0.0.1:16686').rstrip('/')
required={'dispatch-api','dispatch-relay','dispatch-worker'}
for _ in range(45):
    try:
        query=urlencode({'service':'dispatch-worker','operation':'dispatch.solve','limit':100,'start':int((time.time()-900)*1e6),'end':int(time.time()*1e6)})
        with urllib.request.urlopen(base+'/api/traces?'+query,timeout=5) as r:
            traces=json.load(r)['data']
        for trace in traces:
            if not any(t['key']=='batch_id' and t['value']==batch['id'] for s in trace['spans'] for t in s['tags']): continue
            services={p['serviceName'] for p in trace['processes'].values()}
            if required<=services:
                evidence={'batch_id':batch['id'],'trace_id':trace['traceID'],'services':sorted(services),'span_count':len(trace['spans'])}
                out=Path('benchmarks/results/trace.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(evidence,indent=2)+'\n')
                print(json.dumps(evidence,indent=2)); print('PASS: cross-service distributed trace'); raise SystemExit(0)
    except (OSError,ValueError,KeyError): pass
    time.sleep(1)
raise RuntimeError('Required cross-service trace not found in Jaeger')
