# Measured solver benchmark

2 paired synthetic scenarios; 6 executions; strategies: adaptive, greedy, ortools. These are not commercial delivery measurements.

SLA denominator is all orders, including drops. Wall time includes matrix construction and validation; the configured OR-Tools budget covers search only. Adaptive executes its own OR-Tools search, so its candidate may differ from a separate time-limited OR-Tools run.

| Strategy | Fleet km | Objective | Drops | Scenario-mean SLA | Order-weighted SLA | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| adaptive | 1,617.55 | 2,055,862 | 0 | 98.45% | 98.45% | 6495.41 | 6496.61 |
| greedy | 1,617.55 | 2,055,862 | 0 | 98.45% | 98.45% | 1547.24 | 1552.86 |
| ortools | 1,406.76 | 2,375,823 | 0 | 91.85% | 91.85% | 6232.16 | 6309.51 |

adaptive: 0.00% aggregate distance reduction; 0.00% objective reduction versus greedy; 0/2 objective regressions.

ortools: 13.03% aggregate distance reduction; -15.56% objective reduction versus greedy; 2/2 objective regressions.

## Stratified results

| City | Stress | Orders | Strategy | Scenarios | Mean km | SLA | Drops | p50 ms | p95 ms |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| cologne | False | 1000 | adaptive | 2 | 808.78 | 98.45% | 0 | 6495.41 | 6496.61 |
| cologne | False | 1000 | greedy | 2 | 808.78 | 98.45% | 0 | 1547.24 | 1552.86 |
| cologne | False | 1000 | ortools | 2 | 703.38 | 91.85% | 0 | 6232.16 | 6309.51 |
