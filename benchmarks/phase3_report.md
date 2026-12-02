# Measured solver benchmark

100 paired synthetic scenarios; 300 executions; strategies: adaptive, greedy, ortools. These are not commercial delivery measurements.

SLA denominator is all orders, including drops. Wall time includes matrix construction and validation; the configured OR-Tools budget covers search only. Adaptive executes its own OR-Tools search, so its candidate may differ from a separate time-limited OR-Tools run.

| Strategy | Fleet km | Objective | Drops | Scenario-mean SLA | Order-weighted SLA | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| adaptive | 20,698.33 | 28,606,553 | 0 | 97.16% | 95.15% | 2017.09 | 2402.08 |
| greedy | 25,241.53 | 55,618,436 | 0 | 84.24% | 91.40% | 13.88 | 375.03 |
| ortools | 19,694.95 | 29,657,667 | 0 | 96.30% | 92.72% | 2014.20 | 2296.26 |

adaptive: 18.00% aggregate distance reduction; 48.57% objective reduction versus greedy; 0/100 objective regressions.

ortools: 21.97% aggregate distance reduction; 46.68% objective reduction versus greedy; 13/100 objective regressions.

## Stratified results

| City | Stress | Orders | Strategy | Scenarios | Mean km | SLA | Drops | p50 ms | p95 ms |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| cologne | False | 20 | adaptive | 20 | 50.34 | 98.75% | 0 | 2001.69 | 2002.82 |
| cologne | False | 20 | greedy | 20 | 73.09 | 77.00% | 0 | 0.68 | 0.77 |
| cologne | False | 20 | ortools | 20 | 50.34 | 98.75% | 0 | 2001.63 | 2006.84 |
| cologne | False | 50 | adaptive | 20 | 83.41 | 99.50% | 0 | 2005.19 | 2009.49 |
| cologne | False | 50 | greedy | 20 | 139.87 | 76.60% | 0 | 3.58 | 3.62 |
| cologne | False | 50 | ortools | 20 | 83.41 | 99.50% | 0 | 2004.16 | 2006.50 |
| cologne | False | 100 | adaptive | 20 | 132.79 | 99.20% | 0 | 2017.09 | 2022.07 |
| cologne | False | 100 | greedy | 20 | 214.13 | 81.55% | 0 | 13.88 | 15.26 |
| cologne | False | 100 | ortools | 20 | 132.79 | 99.20% | 0 | 2014.11 | 2017.23 |
| cologne | False | 200 | adaptive | 20 | 276.61 | 94.17% | 0 | 2064.43 | 2071.84 |
| cologne | False | 200 | greedy | 20 | 310.08 | 90.12% | 0 | 57.48 | 61.02 |
| cologne | False | 200 | ortools | 20 | 277.02 | 94.12% | 0 | 2052.09 | 2055.15 |
| cologne | False | 500 | adaptive | 20 | 491.76 | 94.15% | 0 | 2396.42 | 2424.74 |
| cologne | False | 500 | greedy | 20 | 524.91 | 95.93% | 0 | 366.87 | 394.14 |
| cologne | False | 500 | ortools | 20 | 441.19 | 89.95% | 0 | 2292.81 | 2315.51 |
