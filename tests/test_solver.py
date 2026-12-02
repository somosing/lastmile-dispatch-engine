import pytest
from dispatch_engine.domain import Order, Vehicle, Problem, Route, Stop, evaluate
from dispatch_engine.solver import greedy, optimize

@pytest.mark.parametrize('solve',[greedy,optimize])
def test_capacity(solve):
    p=Problem((51,7),tuple(Order(str(i),51,7,1000,1,service=0) for i in range(100)),tuple(Vehicle(str(i),30000,30) for i in range(3)))
    r=solve(p)
    assert len(r.dropped)==10
    assert r.sla_ratio==.9

@pytest.mark.parametrize('solve',[greedy,optimize])
def test_soft_window(solve):
    p=Problem((51,7),(Order('a',51.02,7,1000,1,deadline=1),),(Vehicle('v',10000,10),))
    r=solve(p)
    assert not r.dropped and r.late_seconds>0 and r.sla_ratio==0

def test_checker_rejects_duplicate():
    p=Problem((51,7),(Order('a',51,7,1000,1),),(Vehicle('v',10000,10),))
    with pytest.raises(ValueError): evaluate(p,(Route('v',(Stop('a',0),Stop('a',120))),),())


def test_adaptive_never_worse(monkeypatch):
    from dispatch_engine import solver
    from dispatch_engine.domain import Problem,Order,Vehicle
    p=Problem((50.94,6.96),(Order('a',50.941,6.96,1000,1),),(Vehicle('v',10000,10),))
    expected=solver.greedy(p)
    def unavailable(*args): raise RuntimeError('no solution')
    monkeypatch.setattr(solver,'optimize',unavailable)
    assert solver.adaptive(p)==expected
