# Validation status (v0.3.0 release candidate)

## Historical verified evidence (developer laptop, v0.2.0)

- Python 3.12.16 and OR-Tools 9.15.6755: 7/7 tests passed (4.52 s).
- 100 paired synthetic scenarios: 200 recorded solver executions in `benchmarks/results/phase1-full.jsonl`. The raw data is unchanged.
- Real Docker Compose: PostgreSQL and Redis healthy; Alembic migration exit 0; API live/ready HTTP 200; 11 completed smoke-test batches (including ten concurrent smoke clients), no drops, mean solver wall time 1.0349 s. These were small smoke-test scenarios, not a production workload.
- API idempotency and HTTP 409 conflict handling passed. Prometheus scraping healthy. Grafana health endpoint reported database OK after port 3001 remapping.

## Candidate build checks (authoring environment)

- 21 unit/contract tests passed; 11 OR-Tools-dependent tests deselected because the package is unavailable in this offline environment. The API tests use isolated SQLite fixtures and do not replace PostgreSQL integration.
- Python compile, Bash syntax, Compose/YAML parsing and browser JavaScript syntax checked.
- Six synthetic greedy runs (20, 100, 500 orders, two seeds) and report generation completed. Historical benchmark report regenerated from its 200 rows and matched the original aggregate totals.
- Trace propagation helper and HTTP parent persistence tested using an in-memory OpenTelemetry exporter.
- Browser runner could start Chromium, but localhost navigation was blocked by the authoring environment policy; no browser test pass claimed.
- Docker, full OR-Tools suite, real Jaeger, real OSRM, load/recovery, browser, Ruff and GitHub Actions checks require the developer laptop or CI; no new result fabricated.
- `uv.lock` from the developer laptop is intentionally not overwritten; regenerate it with `uv sync --python 3.12` before the locked container build.

## Stable release gates

- [ ] All pytest tests pass with OR-Tools installed; lint and coverage recorded.
- [ ] Docker Compose upgrade preserves existing batches and migration completes.
- [ ] Smoke, load, concurrent same-key idempotency and trace acceptance pass.
- [ ] Broker outage and real SIGKILL recovery pass on dedicated local infrastructure.
- [ ] Actual road graph prepared and road smoke passes.
- [ ] Browser acceptance passes and actual live screenshot generated.
- [ ] 100 paired three-strategy scenarios and 1000-order scale runs complete; no adaptive objective regression versus greedy.
- [ ] Review measured evidence, update README, commit lockfile and publish; CI green.

Scope is a production-oriented static dispatch service, not a production-proven commercial fleet system. No auth, live traffic, dynamic replanning, Kubernetes or cloud deployment is claimed.
