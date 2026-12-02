"""Seeded synthetic scenarios; output JSON lines with measured wall time."""
import argparse
import json
import random
from time import perf_counter
from dispatch_engine.domain import Order, Vehicle, Problem
from dispatch_engine.solver import greedy, optimize


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--seeds',type=int,default=5)
    parser.add_argument('--budget-ms',type=int,default=2000)
    parser.add_argument('--greedy-only',action='store_true')
    args=parser.parse_args()
    for n in (20,50,100,200,500):
        for seed in range(args.seeds):
            rng=random.Random(seed)
            orders=tuple(Order(str(i),50.94+rng.uniform(-.05,.05),6.96+rng.uniform(-.05,.05),rng.randint(5,25)*1000,rng.randint(1,4),deadline=rng.choice((3600,5400,7200))) for i in range(n))
            p=Problem((50.94,6.96),orders,tuple(Vehicle(str(i),600000,60) for i in range(max(2,(n+14)//15))))
            strategies={'greedy':greedy}
            if not args.greedy_only: strategies['ortools']=lambda p:optimize(p,args.budget_ms)
            for name,solve in strategies.items():
                start=perf_counter()
                try:
                    r=solve(p)
                    print(json.dumps(dict(seed=seed,orders=n,strategy=name,wall_ms=round((perf_counter()-start)*1000,3),distance_m=r.distance_m,dropped=len(r.dropped),late_seconds=r.late_seconds,sla_ratio=r.sla_ratio,objective=r.objective)))
                except RuntimeError as exc:
                    print(json.dumps(dict(seed=seed,orders=n,strategy=name,error=str(exc))))

if __name__=='__main__': main()
