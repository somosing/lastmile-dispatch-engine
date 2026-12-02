# Phase 1 measured benchmark
100 paired synthetic Cologne-area scenarios, 20 seeds each, 2 s OR-Tools search limit. Actual user-machine measurements; not production data.

| Orders | Greedy km | OR-Tools km | Greedy SLA | OR-Tools SLA | OR-Tools wall ms |
|---:|---:|---:|---:|---:|---:|
|20|73.09|50.35|77.00%|98.75%|2009.0|
|50|139.87|83.56|76.60%|99.50%|2009.2|
|100|214.13|132.83|81.55%|99.25%|2025.9|
|200|310.08|276.86|90.12%|94.25%|2093.5|
|500|524.91|439.90|95.93%|89.88%|2562.4|

Aggregate distance reduction 22.1%; objective reduction 46.6%; scenario mean SLA 84.24% → 96.33%; order-weighted SLA 91.40% → 92.72%. Zero dropped orders. At 500 orders OR-Tools has worse objective in 13/20 scenarios. Adaptive strategy added after these measurements; not benchmarked yet. Search budget excludes matrix construction and validation.
