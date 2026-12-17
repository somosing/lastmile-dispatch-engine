from fastapi.testclient import TestClient
from test_depot import call

from dispatch_engine import api, security


def test_managed_boundary_and_account_access(call, monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_MODE", "managed")
    monkeypatch.setenv("ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("DISPATCH_SERVICE_TOKEN", "x" * 48)
    with TestClient(api.app) as client:
        assert client.get("/ops").status_code == 200
        assert "script-src 'self'" in client.get("/ops").headers["content-security-policy"]
        assert client.get("/fleet").status_code == 404
        assert client.get("/v1/warehouses").status_code == 404
        assert client.get("/v1/dispatch/batches").status_code == 401
        assert client.get("/metrics").status_code == 401
        assert client.get("/ops", headers={"Host": "attacker.test"}).status_code == 400
        assert client.get("/", follow_redirects=False).headers["location"] == "/ops"
    call("dispatch-1", status=401)
    assert security.service_token_valid("Bearer " + "x" * 48)
    assert not security.service_token_valid("Bearer wrong")


def test_missing_managed_secret_fails_closed(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_MODE", "managed")
    monkeypatch.delenv("DISPATCH_SERVICE_TOKEN", raising=False)
    with TestClient(api.app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503
        assert client.get("/ops").status_code == 503
    monkeypatch.setenv("DEPLOYMENT_MODE", "typo")
    assert not security.configured()
