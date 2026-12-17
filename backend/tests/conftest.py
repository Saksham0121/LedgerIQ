import os

# Set before the app is imported. `make test` provides DATABASE_URL.
os.environ.setdefault("DATABASE_URL", "postgresql://ledgeriq:ledgeriq@localhost:5432/ledgeriq_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("JWT_SECRET", "test-only-secret-test-only-secret")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_engine, sqlalchemy_url
from app.core.security import create_access_token, password_hash
from app.main import app
from app.models import Base, User
from app.services import analyze, export
from app.services.detect import rule_report
from app.services.ingest import job as ingest_job
from app.services.llm import explain
from app.workers import tasks

PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session")
def alembic_config():
    return Config("alembic.ini")


@pytest.fixture(scope="session")
def database(alembic_config):
    """Fresh schema, built by the real migrations, in a database that must end in _test."""
    url = sqlalchemy_url(os.environ["DATABASE_URL"])
    name = make_url(url).database
    if not name.endswith("_test"):
        pytest.exit(f"Refusing to run: tests wipe the database and '{name}' is not *_test")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}):
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config, "head")
    return get_engine()


@pytest.fixture
def db(database):
    with Session(database) as session:
        yield session
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with database.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    return TestClient(app)


class FakeQueue:
    """Records jobs instead of sending them to Redis; `run_all` plays the worker."""

    def __init__(self):
        self.jobs = []

    def enqueue(self, name, *args, **kwargs):
        self.jobs.append((name, args))

    def run_all(self):
        while self.jobs:
            name, args = self.jobs.pop(0)
            assert name in (ingest_job.TASK, analyze.TASK, explain.TASK, export.TASK), name
            getattr(tasks, name.rsplit(".", 1)[1])(*args)


@pytest.fixture
def queue(monkeypatch):
    fake = FakeQueue()
    monkeypatch.setattr(ingest_job, "get_queue", lambda: fake)
    monkeypatch.setattr(analyze, "get_queue", lambda: fake)
    monkeypatch.setattr(explain, "get_queue", lambda name: fake)
    monkeypatch.setattr(export, "get_queue", lambda: fake)
    return fake


@pytest.fixture
def make_user(db):
    def make(role="admin", email=None, is_active=True) -> User:
        user = User(
            email=email or f"{role}@example.test",
            password_hash=password_hash.hash(PASSWORD),
            role=role,
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        return user

    return make


@pytest.fixture
def auth_header(make_user):
    def header(role="admin") -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(make_user(role).id)}"}

    return header


@pytest.fixture(scope="session")
def synthetic(tmp_path_factory):
    """The demo company, enriched, in a Parquet folder, with every rule run on it once.
    Returns (folder, labels, rule hits, rule summary)."""
    folder = tmp_path_factory.mktemp("synthetic")
    return folder, *rule_report.synthetic_run(folder)


@pytest.fixture
def data_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    return tmp_path / "data"


@pytest.fixture
def analysed(db, synthetic):
    """The demo company with rules run, cases built and evaluated (no stats or ML: faster)."""
    from app.models import Dataset
    from app.services import consolidate, evaluate
    from app.services.detect import rules_engine

    labels = synthetic[0] / "labels.parquet"
    if not labels.exists():
        synthetic[1].write_parquet(labels)  # evaluation reads them from the dataset folder
    dataset = Dataset(
        name="demo",
        status="analyzed",
        parquet_path=str(synthetic[0]),
        row_counts={"gl_lines": 1, "expenses": 1},
    )
    db.add(dataset)
    db.commit()
    rules_engine.run(db, dataset)
    consolidate.run(db, dataset)
    evaluate.run(db, dataset)
    return dataset


@pytest.fixture(autouse=True)
def env_independent(monkeypatch):
    """Tests never call a real LLM and always need a login, whatever the developer's .env says."""
    monkeypatch.setattr(get_settings(), "auth_required", True)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    monkeypatch.setattr(get_settings(), "gemini_api_key", None)


class FakeCounters:
    """Just enough of a Redis pipeline for app.core.limits: incr, expire, ttl."""

    def __init__(self):
        self.counts: dict[str, int] = {}
        self.ops: list = []

    def pipeline(self):
        self.ops = []
        return self

    def incr(self, key):
        self.ops.append(("incr", key))

    def expire(self, key, seconds, nx=False):
        self.ops.append(("expire", key))

    def ttl(self, key):
        self.ops.append(("ttl", key))

    def execute(self):
        out = []
        for op, key in self.ops:
            if op == "incr":
                self.counts[key] = self.counts.get(key, 0) + 1
                out.append(self.counts[key])
            else:
                out.append(True if op == "expire" else 60)
        return out


@pytest.fixture(autouse=True)
def counters(monkeypatch):
    """Rate limits count in memory, never in a real Redis."""
    from app.core import limits

    fake = FakeCounters()
    monkeypatch.setattr(limits, "get_redis", lambda: fake)
    return fake
