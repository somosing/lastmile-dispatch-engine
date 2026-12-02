import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('benchmark_report',Path(__file__).parents[1]/'benchmarks'/'report.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
report=module.report


def row(strategy,objective=100,seed=1):
    return dict(strategy=strategy,objective=objective,seed=seed,orders=10,distance_m=50,dropped=1,sla_ratio=.8,wall_ms=100)


def test_paired_report():
    s=report([row('greedy'),row('adaptive',80)])
    assert '20.00% objective reduction' in s and '0/1 objective regressions' in s


def test_incomplete_pairs_rejected():
    with pytest.raises(ValueError): report([row('greedy'),row('adaptive',seed=2)])


def test_bad_adaptive_rejected():
    with pytest.raises(ValueError): report([row('greedy'),row('adaptive',120)])
