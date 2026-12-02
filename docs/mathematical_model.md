# Optimization model

Single depot, heterogeneous fleet, static order wave. Each order is assigned to one vehicle or dropped. Every used route starts and returns at the depot; vehicle load in grams and crates stays within capacity. Earliest arrival and shift end are hard constraints. Arrival later than customer deadline is allowed at a cost. Service time is included before departure to the next stop. No split deliveries, driver breaks, reloads or dynamic traffic.

For routes R and dropped set U, minimize:

```
J = sum(route distance in metres)
    + late_cost * sum(max(0, arrival_i - deadline_i))
    + drop_cost * |U|
```

The OR-Tools routing model uses capacity dimensions for grams and crates, a time dimension including service and travel time, optional customer disjunctions with drop penalty, soft upper bounds on arrival times, and hard vehicle end cumul limits. It uses parallel cheapest insertion followed by Guided Local Search until the configured search budget. This is a heuristic, not a proof of global optimality. The greedy strategy minimizes incremental route-return distance plus late cost while respecting hard feasibility and the drop penalty. Adaptive evaluates both and chooses lower objective (tie: higher SLA).

An independent evaluator verifies unique order partition, vehicle uniqueness, earliest arrival, travel/service feasibility, both capacities and shift return. It recomputes distance, lateness and objective from the same matrix. SLA is the proportion of **all submitted orders** that arrive on time, including dropped orders in the denominator. This is modeled arrival SLA, not observed commercial service quality. Penalty magnitudes are configurable synthetic utility weights, not euro costs.

## Evaluation protocol

Seeded scenario inputs reproducible; wall-clock OR-Tools solutions may vary with hardware/scheduling. Compare paired runs and use scenario-level and order-weighted SLA. Report drops separately and examine per-size regression. Use fresh matrix per strategy to avoid cross-strategy cache bias. Do not compare distances without accounting for dropped orders and SLA. Search budget and measured wall time are separate. Historical phase-1 benchmarks are kept unchanged in `benchmarks/results/phase1-*.jsonl`; v0.3 measurements must be generated locally rather than fabricated. Stress scenarios (`--stress`) use reduced fleet and tighter deadlines.
