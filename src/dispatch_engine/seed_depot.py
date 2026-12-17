"""Populate a newly provisioned demo depot using the normal order transitions."""

from uuid import uuid4

from . import depot


def seed(keys):
    with depot.Session() as session:
        accounts = {
            name: session.get(depot.Account, depot.digest(key)) for name, key in keys.items()
        }

    def place(customer, stop, crates):
        board = depot.order(
            depot.Basket(key=uuid4(), stop=stop, crates=crates),
            accounts[f"customer-{customer}"],
        )
        return board["orders"][-1]

    def change(row, action, actor):
        depot.change(
            row["ref"], depot.Change(version=row["version"], action=action), accounts[actor]
        )

    for i in range(8):
        row = place(i % 4 + 1, i % 5 + 1, 4)
        change(row, "pick", "warehouse-1")
        change(dict(row, version=2), "pack", "warehouse-1")
    board = depot.assign(accounts["dispatch-1"])
    first = set()
    for row in sorted(board["orders"], key=lambda r: (r.get("driver", ""), r.get("position", 0))):
        driver = row.get("driver")
        if driver and driver not in first:
            change(row, "absent" if not first else "deliver", driver)
            first.add(driver)
    place(1, 2, 3)
    row = place(2, 4, 5)
    change(row, "pick", "warehouse-1")
    row = place(3, 5, 4)
    change(row, "pick", "warehouse-1")
    change(dict(row, version=2), "pack", "warehouse-1")
