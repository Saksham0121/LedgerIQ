from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from rq.exceptions import NoSuchJobError

from app.api import system
from app.api.deps import get_current_user
from app.main import app
from app.models import User
from app.workers import tasks

client = TestClient(app)
JOB_ID = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def as_admin():
    app.dependency_overrides[get_current_user] = lambda: User(role="admin")
    yield
    app.dependency_overrides.clear()


def test_ping_task_returns_pong():
    assert tasks.ping()["pong"] is True


def test_enqueue_ping_returns_job_id(monkeypatch):
    enqueued = []

    class FakeQueue:
        def enqueue(self, func, **kwargs):
            enqueued.append(func)
            return SimpleNamespace(id=JOB_ID)

    monkeypatch.setattr(system, "get_queue", FakeQueue)
    resp = client.post("/api/system/ping")
    assert resp.status_code == 202
    assert resp.json() == {"job_id": JOB_ID}
    assert enqueued == [tasks.ping]


def test_ping_status_unknown_job_is_404(monkeypatch):
    def missing(*args, **kwargs):
        raise NoSuchJobError

    monkeypatch.setattr(system.Job, "fetch", missing)
    monkeypatch.setattr(system, "get_redis", lambda: None)
    assert client.get(f"/api/system/ping/{JOB_ID}").status_code == 404


def test_ping_status_rejects_malformed_id():
    assert client.get("/api/system/ping/not-a-job-id!").status_code == 422
