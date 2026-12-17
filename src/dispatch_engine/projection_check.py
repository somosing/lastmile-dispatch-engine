"""Read-only integrity check for order projections. Run off peak on large databases."""

import argparse
import json
import os
from collections import defaultdict
from datetime import datetime

from sqlalchemy import and_, select

from .order_queries import DeliveryTotals
from .order_store import OrderEvent, OrderRow
from .settlement import Handover
from .storage import Session


def check(session, depot_id=None):
    problems = defaultdict(int)
    totals = defaultdict(lambda: [0, 0])
    query = (
        select(OrderRow, OrderEvent.event, Handover.record)
        .outerjoin(
            OrderEvent,
            and_(
                OrderEvent.depot == OrderRow.depot,
                OrderEvent.ref == OrderRow.ref,
                OrderEvent.version == OrderRow.version,
            ),
        )
        .outerjoin(Handover, and_(Handover.depot == OrderRow.depot, Handover.ref == OrderRow.ref))
        .execution_options(yield_per=1000)
    )
    if depot_id:
        query = query.where(OrderRow.depot == depot_id)
    scanned = 0
    for row, event, handover in session.execute(query):
        scanned += 1
        pending = (
            row.state == "delivered" and row.details.get("payment") == "cash" and handover is None
        )
        disputed = bool(
            handover is not None
            and not handover.get("matched", False)
            and not handover.get("resolution")
        )
        if row.handover_pending != pending:
            problems["handover_pending"] += 1
        if row.handover_disputed != disputed:
            problems["handover_disputed"] += 1
        if not event or event.get("state") != row.state:
            problems["latest_event"] += 1
        if row.state == "delivered":
            totals[row.depot][0] += 1
            try:
                if datetime.fromisoformat(event["at"]) <= datetime.fromisoformat(
                    row.details["due"]
                ):
                    totals[row.depot][1] += 1
            except (KeyError, TypeError, ValueError):
                problems["delivery_timestamp"] += 1
    stored_query = select(DeliveryTotals)
    if depot_id:
        stored_query = stored_query.where(DeliveryTotals.depot == depot_id)
    stored = {r.depot: [r.delivered, r.on_time] for r in session.scalars(stored_query)}
    for key in totals.keys() | stored.keys():
        if totals.get(key, [0, 0]) != stored.get(key, [0, 0]):
            problems["delivery_totals"] += 1
    return dict(orders_scanned=scanned, issues=dict(problems), ok=not problems)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depot", help="Limit checks to one depot ID")
    args = parser.parse_args()
    if not os.getenv("DATABASE_URL"):
        parser.error("Set DATABASE_URL explicitly before checking a database")
    with Session() as session:
        result = check(session, args.depot)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
