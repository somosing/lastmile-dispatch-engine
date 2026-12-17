"""Create an organisation and its first administrator from a trusted terminal."""

import argparse
from getpass import getpass

from .identity import create_organisation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--stock", type=int, default=180)
    args = parser.parse_args()
    password = getpass("Administrator password (12–128 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match")
    try:
        depot = create_organisation(args.name, args.email, password, args.stock)
    except ValueError as exc:
        parser.error(str(exc))
    print("Organisation created. Depot ID", depot)


if __name__ == "__main__":
    main()
