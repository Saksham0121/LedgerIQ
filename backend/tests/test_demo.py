import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app import demo
from app.core.config import get_settings
from app.models import Case, Dataset, DetectorWeight, Rule, Suppression, User
from app.services.detect import rules_engine

DEMO_EMAIL = "demo@ledgeriq.test"
DEMO_PASSWORD = "demo-password-123"


@pytest.fixture
def demo_on(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "demo_email", DEMO_EMAIL)
    monkeypatch.setattr(settings, "demo_password", SecretStr(DEMO_PASSWORD))


def login(client, password):
    return client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": password})


def test_login_page_gets_the_demo_account_only_in_demo_mode(client, monkeypatch):
    assert client.get("/api/auth/demo").status_code == 404
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    assert client.get("/api/auth/demo").status_code == 404  # on, but no account configured

    settings = get_settings()
    monkeypatch.setattr(settings, "demo_email", " Demo@LedgerIQ.test ")
    monkeypatch.setattr(settings, "demo_password", SecretStr(DEMO_PASSWORD))
    assert client.get("/api/auth/demo").json() == {"email": DEMO_EMAIL, "password": DEMO_PASSWORD}


def test_demo_account_is_a_viewer_that_follows_the_env(db, client, demo_on, monkeypatch):
    demo.ensure_user(db)
    token = login(client, DEMO_PASSWORD).json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json() == {"email": DEMO_EMAIL, "role": "viewer"}

    monkeypatch.setattr(get_settings(), "demo_password", SecretStr("a-brand-new-password"))
    demo.ensure_user(db)
    assert login(client, DEMO_PASSWORD).status_code == 401
    assert login(client, "a-brand-new-password").status_code == 200
    assert db.scalar(select(func.count()).select_from(User)) == 1


def test_demo_account_never_takes_over_a_real_account(db, demo_on, make_user):
    make_user("admin", email=DEMO_EMAIL)
    with pytest.raises(SystemExit, match="admin"):
        demo.ensure_user(db)
    assert db.scalar(select(User.role)) == "admin"


def test_reset_refuses_outside_demo_mode(db, make_user):
    db.add(Dataset(name="real customer data"))
    db.commit()
    with pytest.raises(SystemExit, match="DEMO_MODE"):
        demo.reset(db, wait=lambda job: None)
    assert db.scalar(select(func.count()).select_from(Dataset)) == 1


def test_reset_wipes_the_server_and_reloads_an_analysed_demo(db, demo_on, queue, data_dir):
    old = Dataset(name="someone's upload")
    db.add(old)
    db.add(Suppression(entity="VEN-0001", pattern="R5"))
    db.add(DetectorWeight(detector_name="R5", weight=0.01))
    db.add(Rule(name="mine", file_path="custom/mine.sql", severity="low", is_custom=True))
    db.commit()
    upload = data_dir / "uploads" / str(old.id) / "gl_lines" / "ledger.csv"
    upload.parent.mkdir(parents=True)
    upload.write_text("txn_id,amount\n1,2\n")
    (data_dir / "exports").mkdir()
    (data_dir / "exports" / "1.xlsx").write_bytes(b"x")
    rules_engine.custom_dir().mkdir(parents=True)
    (rules_engine.custom_dir() / "mine.sql").write_text("SELECT 1")

    dataset_id = demo.reset(db, wait=lambda job: queue.run_all())

    assert db.scalars(select(Dataset.name)).all() == ["Demo company (synthetic)"]
    assert db.scalar(select(func.count()).select_from(Case).where(Case.dataset_id == dataset_id))
    assert not upload.exists()
    assert not (data_dir / "exports").exists()
    assert not rules_engine.custom_dir().exists()
    assert not db.scalars(select(Suppression)).all()
    assert not db.scalars(select(Rule).where(Rule.is_custom)).all()
    r5 = select(DetectorWeight.weight).where(DetectorWeight.detector_name == "R5")
    assert db.scalar(r5) > 0.01  # back to the shipped weight
    assert db.scalar(select(User.role).where(User.email == DEMO_EMAIL)) == "viewer"
