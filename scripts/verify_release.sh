#!/usr/bin/env bash
# Run on a dedicated local development stack; the fault test interrupts Redis and workers.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run ruff check src tests scripts benchmarks alembic
uv run pytest -q --cov=dispatch_engine --cov-report=term-missing
# Caller must run uv sync after updating pyproject.toml; container build uses uv.lock.
docker compose up -d --build
uv run python scripts/smoke.py
uv run python scripts/load_test.py --batches 30 --clients 12 --orders 30
uv run python scripts/trace_smoke.py
uv run python scripts/fault_test.py --confirm-local
uv run python benchmarks/run.py --seeds 20 --orders 20 50 100 200 500 --budget-ms 2000 > benchmarks/results/phase3-full.jsonl
uv run python benchmarks/report.py benchmarks/results/phase3-full.jsonl --output benchmarks/phase3_report.md
uv run python benchmarks/run.py --seeds 2 --orders 1000 --budget-ms 5000 > benchmarks/results/phase3-scale.jsonl
uv run python benchmarks/report.py benchmarks/results/phase3-scale.jsonl --output benchmarks/phase3_scale_report.md
if [[ ${1:-} == --roads || ${1:-} == --all ]]; then
  bash scripts/prepare_osrm.sh
  uv run python scripts/road_smoke.py
fi
if [[ ${1:-} == --all ]]; then
  uv run --group browser playwright install chromium
  uv run --group browser python scripts/browser_smoke.py
fi
echo 'PASS: requested release acceptance checks executed successfully'
