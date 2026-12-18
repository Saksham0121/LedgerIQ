import io
import re

import polars as pl
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import app
from app.services import insights
from app.services.llm import client as llm_client
from app.services.llm import nl_to_sql
from tests.conftest import PASSWORD

PUBLIC = {"/api/health", "/api/health/live", "/api/auth/login", "/api/auth/demo"}


def test_every_endpoint_but_health_and_login_needs_a_login(client):
    checked = 0
    for route, methods in app.openapi()["paths"].items():
        if route in PUBLIC:
            continue
        path = re.sub(r"\{\w+\}", "1", route)  # any id: the login is checked first
        for method in methods:
            resp = client.request(method.upper(), path)
            assert resp.status_code == 401, (method, route, resp.status_code)
            checked += 1
    assert checked > 20  # the loop really ran


def test_export_builds_excel_and_pdf(client, auth_header, analysed, queue, data_dir, db):
    headers = auth_header("viewer")  # reading the results is enough to export them
    files = {}
    for fmt in ("xlsx", "pdf"):
        started = client.post(
            f"/api/datasets/{analysed.id}/export", headers=headers, json={"format": fmt}
        )
        assert started.status_code == 202
        job_id = started.json()["job_id"]
        assert client.get(f"/api/exports/{job_id}", headers=headers).status_code == 409
        queue.run_all()
        resp = client.get(f"/api/exports/{job_id}", headers=headers)
        assert resp.status_code == 200
        assert "ledgeriq-demo-" in resp.headers["content-disposition"]
        files[fmt] = resp.content

    assert files["pdf"].startswith(b"%PDF-") and len(files["pdf"]) > 5_000
    sheets = pl.read_excel(io.BytesIO(files["xlsx"]), sheet_id=0)
    assert list(sheets) == ["Summary", "Cases", "Transactions"]
    cases = client.get(f"/api/cases?dataset_id={analysed.id}&limit=1", headers=headers).json()
    assert sheets["Cases"].height == cases["total"]
    flagged = sheets["Transactions"]
    assert {"Transaction", "Case", "Checks", "Date", "Amount", "Who"} <= set(flagged.columns)
    assert flagged["Amount"].null_count() == 0  # every flagged id was found in the data


def test_export_refuses_what_it_cannot_do(client, auth_header, queue, data_dir, db):
    from app.models import Dataset

    headers = auth_header("admin")
    fresh = Dataset(name="new", status="ready")
    db.add(fresh)
    db.commit()
    url = f"/api/datasets/{fresh.id}/export"
    assert client.post(url, headers=headers, json={"format": "pdf"}).status_code == 409
    assert client.post(url, headers=headers, json={"format": "docx"}).status_code == 422
    assert client.get("/api/exports/999", headers=headers).status_code == 404


def test_actions_land_in_the_audit_log(client, auth_header, analysed, queue, data_dir, make_user):
    admin = make_user("admin", email="boss@example.test")
    login = client.post("/api/auth/login", json={"email": admin.email, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    client.post("/api/auth/login", json={"email": admin.email, "password": "wrong-password"})
    case = client.get(f"/api/cases?dataset_id={analysed.id}&limit=1", headers=headers).json()
    case = case["items"][0]
    client.post(f"/api/cases/{case['id']}/feedback", headers=headers, json={"decision": "confirm"})
    added = client.post(
        "/api/suppressions", headers=headers, json={"entity": "V1", "pattern": "R1"}
    ).json()
    client.delete(f"/api/suppressions/{added['id']}", headers=headers)
    rule = client.get("/api/rules", headers=headers).json()[0]
    client.patch(f"/api/rules/{rule['id']}", headers=headers, json={"enabled": False})
    client.post(f"/api/datasets/{analysed.id}/export", headers=headers, json={"format": "pdf"})
    queue.run_all()  # a queued export makes the dataset busy
    client.post(f"/api/datasets/{analysed.id}/analyze", headers=headers)

    log = client.get("/api/audit", headers=headers).json()
    assert [e["action"] for e in log] == [
        "analyze",
        "export",
        "rule_toggle",
        "suppression_remove",
        "suppression_add",
        "feedback",
        "login_failed",
        "login",
    ]
    assert log[-1]["user"] == log[-2]["user"] == admin.email  # the account that was tried
    assert log[-2]["details"]["email"] == admin.email
    assert log[2]["details"] == {"rule": rule["name"], "enabled": False}
    assert client.get("/api/audit", headers=auth_header("reviewer")).status_code == 403
    assert len(client.get("/api/audit?limit=2", headers=headers).json()) == 2


def test_login_is_rate_limited_per_address(client, make_user):
    user = make_user("viewer")
    for _ in range(10):
        bad = client.post("/api/auth/login", json={"email": user.email, "password": "nope"})
        assert bad.status_code == 401
    good = client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert good.status_code == 429 and good.headers["retry-after"] == "60"


def test_ask_is_rate_limited_per_user_and_logged(client, auth_header, analysed, monkeypatch, db):
    from app.api.ask import ASK_LIMIT
    from app.models import AuditLog

    monkeypatch.setattr(llm_client, "available", lambda: True)
    monkeypatch.setattr(nl_to_sql, "answer", lambda db, dataset, q: {"question": q})
    headers = auth_header("viewer")
    body = {"dataset_id": analysed.id, "question": "Which vendors were paid twice?"}
    for _ in range(ASK_LIMIT[0]):
        assert client.post("/api/ask", headers=headers, json=body).status_code == 200
    assert client.post("/api/ask", headers=headers, json=body).status_code == 429
    assert db.query(AuditLog).filter_by(action="ask").count() == ASK_LIMIT[0]


def test_a_crash_answers_json_without_the_traceback(auth_header, analysed, monkeypatch):
    def boom(db, dataset):
        raise RuntimeError("secret internals at /app/app/services/insights.py")

    monkeypatch.setattr(insights, "overview", boom)
    quiet = TestClient(app, raise_server_exceptions=False)
    resp = quiet.get(f"/api/datasets/{analysed.id}/overview", headers=auth_header("viewer"))
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Something went wrong on our side. Try again."}
    assert "secret" not in resp.text


def test_other_sites_get_no_cors_access(client, auth_header):
    resp = client.get(
        "/api/auth/me", headers=auth_header("viewer") | {"Origin": "https://evil.example"}
    )
    assert resp.status_code == 200 and "access-control-allow-origin" not in resp.headers
    preflight = client.options(
        "/api/auth/me",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in preflight.headers


@pytest.mark.parametrize("secret", ["CHANGE_ME", "CHANGE_ME" * 4, "short"])
def test_startup_refuses_a_weak_or_example_jwt_secret(secret):
    with pytest.raises(ValidationError):
        Settings(database_url="postgresql://x", redis_url="redis://x", jwt_secret=secret)
