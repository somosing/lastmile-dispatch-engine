from dataclasses import replace
from .domain import Problem, Result, Route, Stop, evaluate, matrices


def greedy(p: Problem) -> Result:
    d,t=matrices(p); remaining=set(range(1,len(p.orders)+1)); routes=[]
    for v in p.vehicles:
        prev=clock=grams=crates=0; stops=[]
        while remaining:
            candidates=[]
            for i in sorted(remaining):
                o=p.orders[i-1]; arrival=max(o.earliest,clock+t[prev][i])
                cost=d[prev][i]+d[i][0]-d[prev][0]+p.late_cost*max(0,arrival-o.deadline)
                if grams+o.grams<=v.grams and crates+o.crates<=v.crates and arrival+o.service+t[i][0]<=v.shift_end and (not p.hard_deadlines or arrival+o.service<=o.deadline) and cost<p.drop_cost:
                    candidates.append((cost,i,arrival))
            if not candidates: break
            _,i,arrival=min(candidates); o=p.orders[i-1]
            stops.append(Stop(o.id,arrival)); remaining.remove(i)
            grams+=o.grams; crates+=o.crates; prev=i; clock=arrival+o.service
        routes.append(Route(v.id,tuple(stops)))
    return replace(evaluate(p,tuple(routes),tuple(p.orders[i-1].id for i in sorted(remaining))), solver_used="greedy")


def optimize(p: Problem, budget_ms: int=2000) -> Result:
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    if not 1<=budget_ms<=60000: raise ValueError('invalid budget')
    d,t=matrices(p); n=len(p.orders)+1
    manager=pywrapcp.RoutingIndexManager(n,len(p.vehicles),0)
    model=pywrapcp.RoutingModel(manager)
    def node(i): return manager.IndexToNode(i)
    dist=model.RegisterTransitCallback(lambda i,j:d[node(i)][node(j)])
    model.SetArcCostEvaluatorOfAllVehicles(dist)
    service=[0]+[o.service for o in p.orders]
    time=model.RegisterTransitCallback(lambda i,j:t[node(i)][node(j)]+service[node(i)])
    horizon=max(v.shift_end for v in p.vehicles)
    model.AddDimension(time,horizon,horizon,True,'Time')
    dim=model.GetDimensionOrDie('Time')
    for k,v in enumerate(p.vehicles): dim.CumulVar(model.End(k)).SetMax(v.shift_end)
    for name in ('grams','crates'):
        amounts=[0]+[getattr(o,name) for o in p.orders]
        callback=model.RegisterUnaryTransitCallback(lambda i, a=amounts:a[node(i)])
        model.AddDimensionWithVehicleCapacity(callback,0,[getattr(v,name) for v in p.vehicles],True,name)
    for i,o in enumerate(p.orders,1):
        idx=manager.NodeToIndex(i)
        if o.earliest>horizon or (p.hard_deadlines and o.earliest+o.service>o.deadline):
            model.ActiveVar(idx).SetValue(0)
        else:
            dim.CumulVar(idx).SetMin(o.earliest)
            if p.hard_deadlines: dim.CumulVar(idx).SetMax(o.deadline-o.service)
        if not p.hard_deadlines: dim.SetCumulVarSoftUpperBound(idx,o.deadline,p.late_cost)
        model.AddDisjunction([idx],p.drop_cost)
    params=pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy=routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic=routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromMilliseconds(budget_ms)
    solution=model.SolveWithParameters(params)
    if solution is None: raise RuntimeError("OR-Tools returned no solution within search budget")
    routes=[]; assigned=set()
    for k,v in enumerate(p.vehicles):
        idx=model.Start(k); stops=[]
        while not model.IsEnd(idx):
            i=node(idx)
            if i:
                o=p.orders[i-1]; assigned.add(o.id)
                stops.append(Stop(o.id,solution.Value(dim.CumulVar(idx))))
            idx=solution.Value(model.NextVar(idx))
        routes.append(Route(v.id,tuple(stops)))
    return replace(evaluate(p,tuple(routes),tuple(o.id for o in p.orders if o.id not in assigned)), solver_used="ortools")


def adaptive(p: Problem, budget_ms: int=2000) -> Result:
    """Return the best independently validated candidate under the shared objective."""
    if not 1<=budget_ms<=60000: raise ValueError("invalid budget")
    baseline = greedy(p)
    try:
        candidate = optimize(p, budget_ms)
    except RuntimeError:
        return baseline
    return min((baseline, candidate), key=lambda r: (r.objective, -r.sla_ratio))
