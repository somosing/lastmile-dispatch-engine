from time import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from dispatch_engine import api, depot, identity

PASSWORD = "a long test password"
NEW_PASSWORD = "another long test password"


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'identity.db'}")
    depot.Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(depot, "Session", sessions)
    monkeypatch.setattr(identity, "Session", sessions)
    with TestClient(api.app) as client:

        def req(method, path, token="", body=None, status=200):
            r = client.request(
                method,
                path,
                headers={"Authorization": "Bearer " + token} if token else {},
                json=body,
            )
            assert r.status_code == status, r.text
            return r.json() if r.content else None

        def login(email, password=PASSWORD, status=200):
            result = req(
                "POST", "/v1/auth/login", body=dict(email=email, password=password), status=status
            )
            return result["token"] if status == 200 else None

        yield req, login, sessions
    engine.dispose()


def test_members_and_tenant_isolation(env):
    req, login, sessions = env
    identity.create_organisation("North", "admin@north.test", PASSWORD)
    identity.create_organisation("South", "admin@south.test", PASSWORD)
    north, south = login("admin@north.test"), login("admin@south.test")
    member = req(
        "POST",
        "/v1/organisation/members",
        north,
        dict(email="driver@north.test", password=PASSWORD, role="driver"),
        201,
    )
    driver = login("driver@north.test")
    assert req("GET", "/v1/auth/me", driver)["role"] == "driver"
    assert req("GET", "/v1/depot/overview", north)["drivers"] == ["driver-1"]
    assert len(req("GET", "/v1/organisation/members", south)) == 1
    req("GET", "/v1/organisation/members", driver, status=403)
    req("POST", f"/v1/organisation/members/{member['id']}/status", south, dict(active=False), 404)
    req("POST", f"/v1/organisation/members/{member['id']}/status", north, dict(active=False))
    req("GET", "/v1/auth/me", driver, status=401)
    login("driver@north.test", status=401)
    req("POST", f"/v1/organisation/members/{member['id']}/status", north, dict(active=True))
    driver = login("driver@north.test")
    req(
        "POST",
        f"/v1/organisation/members/{member['id']}/password",
        north,
        dict(password=NEW_PASSWORD),
        204,
    )
    req("GET", "/v1/auth/me", driver, status=401)
    login("driver@north.test", NEW_PASSWORD)
    with sessions() as s:
        assert len(s.scalars(select(identity.IdentityEvent)).all()) >= 6


def test_session_expiry_logout_and_password_change(env, monkeypatch):
    req, login, sessions = env
    identity.create_organisation("Depot", "admin@depot.test", PASSWORD)
    token = login("admin@depot.test")
    req("POST", "/v1/auth/logout", token, status=204)
    req("GET", "/v1/auth/me", token, status=401)
    token = login("admin@depot.test")
    with sessions.begin() as s:
        row = s.get(identity.LoginSession, identity.token_digest(token))
        row.seen = int(time()) - identity.IDLE_SECONDS - 1
    req("GET", "/v1/auth/me", token, status=401)
    token = login("admin@depot.test")
    req("POST", "/v1/auth/password", token, dict(current="wrong", password=NEW_PASSWORD), 401)
    req("POST", "/v1/auth/password", token, dict(current=PASSWORD, password=NEW_PASSWORD), 204)
    req("GET", "/v1/auth/me", token, status=401)
    login("admin@depot.test", NEW_PASSWORD)


def test_driver_cannot_be_disabled_with_open_stops(env):
    req, login, _ = env
    identity.create_organisation("Depot", "admin@depot.test", PASSWORD)
    admin = login("admin@depot.test")
    members = []
    for role in ["driver", "customer", "warehouse"]:
        m = req(
            "POST",
            "/v1/organisation/members",
            admin,
            dict(email=role + "@depot.test", password=PASSWORD, role=role),
            201,
        )
        members.append(m)
    customer = login("customer@depot.test")
    warehouse = login("warehouse@depot.test")
    req("POST", "/v1/depot/orders", customer, dict(key=str(uuid4()), crates=4, stop=1))
    for version, action in enumerate(["pick", "pack"], 1):
        req("POST", "/v1/depot/orders/MS-1001", warehouse, dict(version=version, action=action))
    req("POST", "/v1/depot/dispatch", admin)
    req(
        "POST",
        f"/v1/organisation/members/{members[0]['id']}/status",
        admin,
        dict(active=False),
        409,
    )


def test_password_storage_and_login_lock(env):
    req, login, sessions = env
    identity.create_organisation("Depot", "admin@depot.test", PASSWORD)
    with sessions() as s:
        a = s.scalar(select(identity.Identity))
        assert PASSWORD not in a.password_hash and identity.verify(PASSWORD, a.password_hash)
    for _ in range(5):
        login("admin@depot.test", "wrong password", 401)
    login("admin@depot.test", PASSWORD, 401)
    login("missing@depot.test", PASSWORD, 401)


def test_managed_organisation_login(env, monkeypatch):
    req, login, _ = env
    monkeypatch.setenv("DEPLOYMENT_MODE", "managed")
    monkeypatch.setenv("ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("DISPATCH_SERVICE_TOKEN", "y" * 48)
    identity.create_organisation("Managed depot", "admin@managed.test", "a long test password")
    token = login("admin@managed.test")
    assert req("GET", "/v1/depot/overview", token)["can_manage"]


def test_checkout_capacity_and_retry(env, monkeypatch):
    req, login, sessions = env
    tenant = identity.create_organisation("Depot", "admin@depot.test", PASSWORD)
    admin = login("admin@depot.test")

    def add(role):
        req(
            "POST",
            "/v1/organisation/members",
            admin,
            dict(email=role + "@depot.test", password=PASSWORD, role=role),
            201,
        )

    add("customer")
    customer = login("customer@depot.test")
    body = dict(key=str(uuid4()), crates=12, stop=1)

    def place(payload, status):
        return req("POST", "/v1/depot/orders", customer, payload, status)

    place(body, 409)
    add("driver")
    from dispatch_engine import admission
    from dispatch_engine.routing import RoutingError

    with monkeypatch.context() as m:

        def fail(_):
            raise RoutingError("Unavailable")

        m.setattr(admission, "depot_config", fail)
        place(body, 503)
    assert req("GET", "/v1/depot", admin)["stock"] == 180
    assert place(body, 200) == place(body, 200)
    place(dict(body, key=str(uuid4())), 409)
    assert req("GET", "/v1/depot", admin)["stock"] == 168
    req("POST", "/v1/depot/orders/MS-1001", customer, dict(action="cancel", version=1))
    assert place(dict(body, key=str(uuid4())), 200)["orders"][-1]["ref"] == "MS-1002"
    from dispatch_engine.order_store import OrderEvent

    with sessions() as s:
        assert s.query(OrderEvent).filter_by(depot=tenant).count() == 3


def test_logout_all(env):
    req, login, _ = env
    identity.create_organisation("North", "admin@north.test", PASSWORD)
    a, b = login("admin@north.test"), login("admin@north.test")
    req("POST", "/v1/auth/logout-all", a, status=204)
    for token in [a, b]:
        req("GET", "/v1/auth/me", token, status=401)
