import pytest
from fastapi.testclient import TestClient

from app.api import health
from app.main import app

client = TestClient(app)


def test_live_needs_no_dependencies():
    resp = client.get("/api/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_health_ok_when_db_and_redis_up(monkeypatch):
    monkeypatch.setattr(health, "check_db", lambda: True)
    monkeypatch.setattr(health, "check_redis", lambda: True)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "checks": {"db": "ok", "redis": "ok"}}


@pytest.mark.parametrize(("db", "rds"), [(False, True), (True, False), (False, False)])
def test_health_503_when_a_dependency_is_down(monkeypatch, db, rds):
    monkeypatch.setattr(health, "check_db", lambda: db)
    monkeypatch.setattr(health, "check_redis", lambda: rds)
    resp = client.get("/api/health")
    assert resp.status_code == 503
    assert resp.json()["status"] == "degraded"
