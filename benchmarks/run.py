"""Seeded synthetic scenarios; each strategy starts with a fresh matrix cache."""
import argparse
import json
import random
from dataclasses import replace
from time import perf_counter
from dispatch_engine.domain import Order, Vehicle, Problem
from dispatch_engine.solver import greedy, optimize, adaptive


def scenario(n, seed, city='cologne', stress=False):
    hubs={'cologne':(50.94,6.96),'munster':(51.96,7.63),'berlin':(52.52,13.405)}
    lat,lon=hubs[city]; rng=random.Random(seed)
    orders=tuple(Order(str(i),lat+rng.uniform(-.05,.05),lon+rng.uniform(-.05,.05),rng.randint(5,25)*1000,rng.randint(1,4),deadline=rng.choice((1800,3600,5400) if stress else (3600,5400,7200))) for i in range(n))
    count=max(1,(n+29)//30) if stress else max(2,(n+14)//15)
    return Problem((lat,lon),orders,tuple(Vehicle(str(i),600000,60) for i in range(count)))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--seeds',type=int,default=5)
    parser.add_argument('--budget-ms',type=int,default=2000)
    parser.add_argument('--orders',type=int,nargs='+',default=[20,50,100,200,500])
    parser.add_argument('--cities',nargs='+',choices=['cologne','munster','berlin'],default=['cologne'])
    parser.add_argument('--stress',action='store_true',help='Use tighter deadlines and a smaller fleet')
    parser.add_argument('--strategies',nargs='+',choices=['greedy','ortools','adaptive'],default=['greedy','ortools','adaptive'])
    parser.add_argument('--greedy-only',action='store_true')
    args=parser.parse_args()
    if args.seeds<1 or not 1<=args.budget_ms<=60000 or any(not 1<=n<=1000 for n in args.orders):
        parser.error('Invalid seeds, order count or search budget')
    strategies={'greedy':greedy,'ortools':lambda p:optimize(p,args.budget_ms),'adaptive':lambda p:adaptive(p,args.budget_ms)}
    names=['greedy'] if args.greedy_only else args.strategies
    for city in args.cities:
        for n in args.orders:
            for seed in range(args.seeds):
                original=scenario(n,seed,city,args.stress)
                baseline=None
                for name in names:
                    p=replace(original); start=perf_counter()
                    row=dict(seed=seed,orders=n,city=city,stress=args.stress,strategy=name,search_budget_ms=args.budget_ms)
                    try:
                        r=strategies[name](p)
                        row.update(wall_ms=round((perf_counter()-start)*1000,3),distance_m=r.distance_m,dropped=len(r.dropped),late_seconds=r.late_seconds,sla_ratio=r.sla_ratio,objective=r.objective,solver_used=r.solver_used)
                        if name=='greedy': baseline=r.objective
                        if name=='adaptive' and baseline is not None:
                            assert r.objective<=baseline, 'adaptive regression'
                    except RuntimeError as exc:
                        row['error']=str(exc)
                    print(json.dumps(row),flush=True)

if __name__=='__main__': main()
