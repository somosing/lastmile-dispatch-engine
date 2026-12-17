"""Generate fictional depot history in a temporary SQLite database and benchmark reads."""

import argparse
import json
import math
import statistics
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random
from time import perf_counter
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, insert
from sqlalchemy.orm import sessionmaker

from dispatch_engine import depot
from dispatch_engine.order_store import OrderRow, OrderEvent, read_orders
from dispatch_engine.order_queries import DeliveryTotals
from dispatch_engine.settlement import Handover


def seed(session, count, seed_value=42):
    """Populate only the supplied session. No real accounts or addresses are generated."""
    rng = Random(seed_value)
    anchor = datetime(2026, 12, 1, 18, tzinfo=timezone.utc)
    d = depot.Depot(id="synthetic-depot", stock=180, next_order=1001 + count)
    session.add(d)
    session.flush()
    orders, events, handovers = [], [], []
    delivered = punctual = 0

    def flush():
        if orders:
            session.execute(insert(OrderRow.__table__), orders)
            session.execute(insert(OrderEvent.__table__), events)
            if handovers:
                session.execute(insert(Handover.__table__), handovers)
            orders.clear()
            events.clear()
            handovers.clear()

    for i in range(count):
        ref = f"MS-{1001 + i}"
        at = anchor - timedelta(minutes=(count - i) * 3)
        due = at + timedelta(minutes=120)
        if i >= count - min(12, count):
            states = [("accepted", 0), ("picking", 3)]
        elif rng.random() < 0.08:
            states = [("accepted", 0), ("cancelled", 2)]
        else:
            elapsed = rng.randint(55, 140)
            states = [
                ("accepted", 0),
                ("picking", 3),
                ("packed", 10),
                ("assigned", 15),
                ("delivered", elapsed),
            ]
        state = states[-1][0]
        cash = state == "delivered"
        pending = cash and rng.random() < 0.025
        disputed = cash and not pending and rng.random() < 0.015
        details = dict(
            due=due.isoformat(),
            stop=1 + i % 5,
            crates=2,
            grams=19000,
            payment="cash",
            total=1227,
            pfand=330,
            subtotal=897,
            address="Testweg 4, 48143 Münster",
            items=[
                dict(
                    sku="W01",
                    qty=1,
                    name="Mineralwasser Classic",
                    pack="12 × 0.75 l Glas",
                    cents=699,
                    pfand=330,
                ),
                dict(sku="B01", qty=2, name="Haferflocken zart", pack="500 g", cents=99, pfand=0),
            ],
        )
        if cash:
            delivered += 1
            punctual += states[-1][1] <= 120
            details["receipt"] = dict(cents=897, credit=330, empties=[dict(sku="W01", qty=1)])
            if not pending:
                handovers.append(
                    dict(
                        depot=d.id,
                        ref=ref,
                        record=dict(
                            cents=895 if disputed else 897,
                            matched=not disputed,
                            variance=-2 if disputed else 0,
                            empties={"W01": 1},
                        ),
                    )
                )
        orders.append(
            dict(
                depot=d.id,
                ref=ref,
                number=1001 + i,
                customer=f"customer-{i % 100 + 1}",
                key=str(uuid5(NAMESPACE_URL, f"synthetic-{seed_value}-{i}")),
                driver=f"driver-{i % 6 + 1}" if cash else None,
                state=state,
                version=len(states),
                details=details,
                handover_pending=pending,
                handover_disputed=disputed,
            )
        )
        for v, (step, minutes) in enumerate(states, 1):
            events.append(
                dict(
                    depot=d.id,
                    ref=ref,
                    version=v,
                    event=dict(
                        state=step,
                        actor="synthetic",
                        at=(at + timedelta(minutes=minutes)).isoformat(),
                    ),
                )
            )
        if len(orders) >= 500:
            flush()
    flush()
    session.add(DeliveryTotals(depot=d.id, delivered=delivered, on_time=punctual))
    session.flush()
    return d.id


def benchmark(count, runs, seed_value):
    with tempfile.TemporaryDirectory(prefix="lastmile-history-") as directory:
        engine = create_engine(f"sqlite:///{Path(directory) / 'synthetic.db'}")
        depot.Base.metadata.create_all(engine)
        sessions = sessionmaker(engine, expire_on_commit=False)
        with sessions.begin() as s:
            depot_id = seed(s, count, seed_value)
        actor = SimpleNamespace(role="dispatch", name="dispatch-1", depot=depot_id)

        def run_read(paged):
            with sessions() as s:
                d = s.get(depot.Depot, depot_id)
                if paged:
                    return depot.view(d, actor)
                return dict(orders=depot.serialize_orders(d, actor, read_orders(d, actor)))

        results = {}
        for label, paged in (("full_history", False), ("live_board", True)):
            times = []
            for _ in range(runs):
                start = perf_counter()
                response = run_read(paged)
                encoded = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode()
                times.append((perf_counter() - start) * 1000)
            results[label] = dict(
                rows=len(response["orders"]),
                bytes=len(encoded),
                p50_ms=round(statistics.median(times), 2),
                p95_ms=round(sorted(times)[math.ceil(0.95 * len(times)) - 1], 2),
            )
        engine.dispose()
        return dict(
            database="temporary SQLite", orders=count, runs=runs, seed=seed_value, results=results
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--orders", type=int, default=10000)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if not 1 <= args.orders <= 100000 or not 1 <= args.runs <= 20:
        parser.error("Use 1–100000 orders and 1–20 runs")
    print(json.dumps(benchmark(args.orders, args.runs, args.seed), indent=2))
