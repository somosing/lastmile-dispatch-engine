import random
import pytest
from dispatch_engine.domain import Problem,Order,Vehicle,Route,Stop,evaluate
from dispatch_engine.solver import greedy,adaptive

@pytest.mark.parametrize('seed',range(8))
def test_seeded_constraints(seed):
    rng=random.Random(seed)
    orders=tuple(Order(str(i),50.94+rng.uniform(-.015,.015),6.96+rng.uniform(-.015,.015),rng.randint(1,20)*1000,rng.randint(1,4),earliest=rng.randint(0,200),deadline=rng.randint(300,1200)) for i in range(20))
    p=Problem((50.94,6.96),orders,(Vehicle('a',100000,15,1600),Vehicle('b',200000,30,2600)))
    baseline=greedy(p);result=adaptive(p,200)
    assert result.objective<=baseline.objective
    checked=evaluate(p,result.routes,result.dropped)
    assert checked.objective==result.objective and checked.sla_ratio==result.sla_ratio


def test_hard_earliest_and_shift():
    p=Problem((51,7),(Order('a',51,7,1000,1,earliest=500,deadline=600,service=10),),(Vehicle('v',10000,10,400),))
    r=greedy(p); assert r.dropped==('a',)
    with pytest.raises(ValueError): evaluate(p,(Route('v',(Stop('a',499),)),),())
    with pytest.raises(ValueError): evaluate(p,(Route('v',(Stop('a',500),)),),())


def test_crate_limit_independent_of_weight():
    p=Problem((51,7),(Order('a',51,7,1,8,service=0),Order('b',51,7,1,8,service=0)),(Vehicle('v',100000,10),))
    r=greedy(p); assert len(r.dropped)==1
