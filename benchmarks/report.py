"""Aggregate actual measurements; refuse incomplete or failed paired runs."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean, median
import math


def p95(xs):
    v=sorted(xs); return v[math.ceil(.95*len(v))-1]


def aggregate(rows):
    return dict(n=len(rows),distance=sum(r['distance_m'] for r in rows),objective=sum(r['objective'] for r in rows),dropped=sum(r['dropped'] for r in rows),sla=mean(r['sla_ratio'] for r in rows),weighted_sla=sum(r['orders']*r['sla_ratio'] for r in rows)/sum(r['orders'] for r in rows),wall=median(r['wall_ms'] for r in rows),p95=p95([r['wall_ms'] for r in rows]))


def report(rows):
    if not rows or any('error' in r for r in rows): raise ValueError('Empty or failed benchmark; do not aggregate as a complete run')
    paired=defaultdict(dict)
    for r in rows:
        key=(r.get('city','cologne'),r.get('stress',False),r['orders'],r['seed'],r.get('search_budget_ms',0))
        if r['strategy'] in paired[key]: raise ValueError('duplicate scenario strategy')
        paired[key][r['strategy']]=r
    names=sorted({r['strategy'] for r in rows})
    if any(set(g)!=set(names) for g in paired.values()): raise ValueError('Incomplete paired scenario set')
    for g in paired.values():
        if 'greedy' in g and 'adaptive' in g and g['adaptive']['objective']>g['greedy']['objective']:
            raise ValueError('Adaptive baseline regression')
    text=['# Measured solver benchmark','',f'{len(paired)} paired synthetic scenarios; {len(rows)} executions; strategies: {", ".join(names)}. These are not commercial delivery measurements.','', 'SLA denominator is all orders, including drops. Wall time includes matrix construction and validation; the configured OR-Tools budget covers search only. Adaptive executes its own OR-Tools search, so its candidate may differ from a separate time-limited OR-Tools run.','', '| Strategy | Fleet km | Objective | Drops | Scenario-mean SLA | Order-weighted SLA | p50 ms | p95 ms |','|---|---:|---:|---:|---:|---:|---:|---:|']
    totals={n:aggregate([r for r in rows if r['strategy']==n]) for n in names}
    for n,a in totals.items(): text.append(f"| {n} | {a['distance']/1000:,.2f} | {a['objective']:,} | {a['dropped']} | {a['sla']:.2%} | {a['weighted_sla']:.2%} | {a['wall']:.2f} | {a['p95']:.2f} |")
    if 'greedy' in totals:
        b=totals['greedy']
        for n,a in totals.items():
            if n=='greedy': continue
            dr=1-a['distance']/b['distance'] if b['distance'] else 0
            ob=1-a['objective']/b['objective'] if b['objective'] else 0
            regressions=sum(g[n]['objective']>g['greedy']['objective'] for g in paired.values())
            text.extend(['',f'{n}: {dr:.2%} aggregate distance reduction; {ob:.2%} objective reduction versus greedy; {regressions}/{len(paired)} objective regressions.'])
    text+=['','## Stratified results','','| City | Stress | Orders | Strategy | Scenarios | Mean km | SLA | Drops | p50 ms | p95 ms |','|---|---|---:|---|---:|---:|---:|---:|---:|---:|']
    strata=defaultdict(list)
    for r in rows: strata[(r.get('city','cologne'),r.get('stress',False),r['orders'],r['strategy'])].append(r)
    for (city,stress,n,name),group in sorted(strata.items()):
        a=aggregate(group);text.append(f"| {city} | {stress} | {n} | {name} | {a['n']} | {a['distance']/1000/a['n']:.2f} | {a['sla']:.2%} | {a['dropped']} | {a['wall']:.2f} | {a['p95']:.2f} |")
    return '\n'.join(text)+'\n'


def main():
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    rows=[json.loads(line) for line in a.input.read_text().splitlines() if line.strip()]
    result=report(rows);a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(result);print(result)

if __name__=='__main__': main()
