"""Use only an isolated PostgreSQL test database. Creates one temporary organisation."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_urlsafe
from uuid import uuid4
from fastapi import HTTPException
from dispatch_engine import identity, depot
from dispatch_engine.storage import Session
from dispatch_engine.order_store import OrderEvent, OrderRow


def main():
    suffix = uuid4().hex + "@example.test"
    tenant = identity.create_organisation("Concurrency test", "admin" + suffix, token_urlsafe(24))
    with Session() as s:
        admin = s.query(identity.Identity).filter_by(depot=tenant).one()
    for role in ["driver", "customer", "customer"]:
        identity.create_member(
            identity.MemberCreate(
                email=uuid4().hex + suffix, password=token_urlsafe(24), role=role
            ),
            admin,
        )
    with Session() as s:
        customers = s.query(identity.Identity).filter_by(depot=tenant, role="customer").all()

    def submit(pair):
        actor, body = pair
        try:
            depot.order(body, actor)
            return 200
        except HTTPException as e:
            return e.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(submit, [(a, depot.Basket(key=uuid4(), stop=1, crates=12)) for a in customers])
        )
        assert sorted(results) == [200, 409], results
        pair = (customers[0], depot.Basket(key=uuid4(), stop=2, crates=8))
        assert list(pool.map(submit, [pair] * 8)) == [200] * 8
    with Session() as s:
        assert s.get(depot.Depot, tenant).stock == 160
        for model in (OrderRow, OrderEvent):
            assert s.query(model).filter_by(depot=tenant).count() == 2
    print("PASS: one of two competing orders accepted, eight retries reserved once, two events")


if __name__ == "__main__":
    main()
