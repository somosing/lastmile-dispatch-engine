"""Deployment boundary for the local demo and the managed deployment profile."""

import os
from hmac import compare_digest


def mode():
    return os.getenv("DEPLOYMENT_MODE", "local")


def service_token_valid(header):
    expected = os.getenv("DISPATCH_SERVICE_TOKEN", "")
    supplied = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
    return len(expected) >= 32 and compare_digest(supplied.encode(), expected.encode())


def configured():
    return mode() in ("local", "managed") and (
        mode() == "local"
        or (
            len(os.getenv("DISPATCH_SERVICE_TOKEN", "")) >= 32
            and os.getenv("DEPOT_ROUTING", "approximate") in ("approximate", "osrm")
        )
    )


def allowed_host(host):
    names = {
        x.strip().lower()
        for x in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,lastmile-api").split(",")
        if x.strip()
    }
    return host.lower() in names
