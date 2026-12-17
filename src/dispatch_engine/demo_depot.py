"""Provision or rotate local credentials. Never supply secrets on the command line."""

import argparse
from getpass import getpass
from secrets import token_urlsafe
from sqlalchemy import select
from . import depot


def rotate(key):
    keys = {}
    with depot.Session.begin() as s:
        account = s.get(depot.Account, depot.digest(key))
        if not account or account.role != "dispatch":
            raise ValueError("Current dispatch key required")
        s.get(depot.Depot, account.depot, with_for_update=True)
        accounts = s.scalars(
            select(depot.Account).where(depot.Account.depot == account.depot).with_for_update()
        ).all()
        if account not in accounts:
            raise ValueError("Already rotated")
        for a in accounts:
            keys[a.name] = token_urlsafe(32)
            a.digest = depot.digest(keys[a.name])
    return keys


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rotate", action="store_true", help="Replace every key in one depot")
    args = parser.parse_args()
    try:
        keys = rotate(getpass("Current dispatch key: ")) if args.rotate else depot.provision()
    except ValueError as exc:
        parser.error(str(exc))
    for name, key in sorted(keys.items()):
        print(f"{name:14} {key}")
