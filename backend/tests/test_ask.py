"""Ask (question -> SQL), suggestions and custom rules, with the LLM mocked."""

import json
from pathlib import Path

import polars as pl
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Rule
from app.services.detect import rules_engine
from app.services.llm import client, hypotheses, nl_to_sql
from app.services.llm.pii import TOKEN

RECORDED = json.loads((Path(__file__).parent / "fixtures" / "ask_two_hotels.json").read_text())


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", SecretStr("test-key"))


@pytest.fixture
def llm(monkeypatch):
    """A scripted model: hands out the queued drafts in order and records what it was sent."""
    script = {"drafts": [], "sent": []}

    def fake_ask(system, facts, output, **kwargs):
        script["sent"].append(json.dumps(facts, default=str))
        return output.model_validate(script["drafts"].pop(0)(facts))

    monkeypatch.setattr(client, "ask", fake_ask)
    return script


def planted(synthetic, kind: str) -> set[str]:
    labels = synthetic[1]
    return set(labels.filter(pl.col("anomaly_type") == kind)["txn_id"])


def test_two_hotels_question_finds_the_planted_cases(db, analysed, synthetic, api_key, llm):
    llm["drafts"].append(lambda facts: RECORDED)
    result = nl_to_sql.answer(db, analysed, "employees with two hotels on the same night")
    assert result["error"] is None and result["attempts"] == 1
    found = {row[result["columns"].index("txn_id")] for row in result["rows"]}
    assert planted(synthetic, "R4") <= found
    assert result["rule_text"].startswith("-- name: two_hotels_same_night\n")
    assert "employee_id" in result["sql"]

    again = nl_to_sql.answer(db, analysed, "employees with two hotels on the same night")
    assert again["rows"] == result["rows"] and len(llm["sent"]) == 1  # cached


def test_a_broken_draft_gets_one_fix_attempt_with_the_error(db, analysed, api_key, llm):
    broken = RECORDED | {"sql": "SELECT claim_id AS txn_id, hotel_name FROM expenses"}
    llm["drafts"] += [lambda facts: broken, lambda facts: RECORDED]
    result = nl_to_sql.answer(db, analysed, "two hotels")
    assert result["error"] is None and result["attempts"] == 2
    assert "Unknown column hotel_name" in llm["sent"][1]

    llm["drafts"] += [lambda facts: broken, lambda facts: broken]
    failed = nl_to_sql.answer(db, analysed, "two hotels again")
    assert failed["attempts"] == 2 and "hotel_name" in failed["sql"]
    assert failed["error"].startswith("Unknown column")


def test_names_in_questions_are_masked_and_restored_for_the_query(db, analysed, api_key, llm):
    claims = pl.read_parquet(f"{analysed.parquet_path}/expenses.parquet")
    employee_id, name = claims.select("employee_id", "employee_name").row(0)

    def by_name(facts):
        token = TOKEN.search(facts["question"]).group(0)
        sql = f"SELECT claim_id AS txn_id, amount FROM expenses WHERE employee_name = '{token}'"
        return RECORDED | {"sql": sql}

    def by_id(facts):
        token = TOKEN.search(facts["question"]).group(0)
        sql = f"SELECT claim_id AS txn_id, amount FROM expenses WHERE employee_id = '{token}'"
        return RECORDED | {"sql": sql}

    llm["drafts"] += [by_name, by_id]
    expected = claims.filter(pl.col("employee_id") == employee_id).height
    named = nl_to_sql.answer(db, analysed, f"Show every claim by {name}")
    assert len(named["rows"]) == expected
    with_id = nl_to_sql.answer(db, analysed, f"All claims filed by {name}, please")
    assert len(with_id["rows"]) == expected
    payload = "\n".join(llm["sent"])
    assert name not in payload and employee_id not in payload


def test_ask_endpoint_needs_a_key(client, auth_header, analysed):
    resp = client.post(
        "/api/ask",
        headers=auth_header("viewer"),
        json={"dataset_id": analysed.id, "question": "x?y"},
    )
    assert resp.status_code == 503


def test_suggestions_fall_back_to_defaults_without_a_key(client, auth_header, analysed):
    resp = client.get(f"/api/ask/suggestions?dataset_id={analysed.id}", headers=auth_header())
    assert resp.status_code == 200 and resp.json() == hypotheses.DEFAULTS


def test_suggestions_from_the_model_are_cached(db, analysed, api_key, llm):
    five = {"hypotheses": [{"title": f"t{i}", "question": f"q{i}?"} for i in range(6)]}
    llm["drafts"].append(lambda facts: five)
    assert len(hypotheses.suggest(db, analysed)) == 5
    assert hypotheses.suggest(db, analysed)[0] == {"title": "t0", "question": "q0?"}
    assert len(llm["sent"]) == 1


def custom(dataset_id, **changes):
    body = RECORDED | {"dataset_id": dataset_id, "name": "TwoHotels"}
    return body | changes


def test_a_saved_query_becomes_a_custom_rule_that_runs(
    client, auth_header, db, analysed, data_dir, synthetic
):
    headers = auth_header("reviewer")
    resp = client.post("/api/rules/custom", headers=headers, json=custom(analysed.id))
    assert resp.status_code == 201, resp.text
    assert resp.json()["is_custom"] and resp.json()["title"] == RECORDED["title"]
    assert (data_dir / "rules" / "custom" / "TwoHotels.sql").exists()
    rule = db.scalar(select(Rule).where(Rule.name == "TwoHotels"))
    assert rule.is_custom and rule.file_path == "custom/TwoHotels.sql"

    summary = rules_engine.run(db, analysed)
    assert summary["TwoHotels"]["hits"] >= len(planted(synthetic, "R4"))

    for bad, why in (
        (custom(analysed.id), "already exists"),
        (custom(analysed.id, name="r5_claims"), "already exists"),
        (custom(analysed.id, name="Drop", sql="DROP TABLE expenses"), "read-only"),
        (custom(analysed.id, name="NoId", sql="SELECT amount FROM expenses"), "txn_id"),
        (custom(analysed.id, name="bad name!"), "Name"),
        (custom(analysed.id, name="BadExpr", exposure_expr="nope"), "Unknown column nope"),
        (
            custom(
                analysed.id,
                name="Reader",
                exposure_expr="(SELECT count(*) FROM read_csv('/etc/passwd'))",
            ),
            "not allowed",
        ),
        (custom(analysed.id, name="BadReq", requires=["expenses.nope"]), "expenses.nope"),
    ):
        resp = client.post("/api/rules/custom", headers=headers, json=bad)
        assert resp.status_code == 422 and why in resp.json()["detail"], resp.text


def test_viewers_cannot_save_rules(client, auth_header, analysed):
    body = custom(analysed.id)
    resp = client.post("/api/rules/custom", headers=auth_header("viewer"), json=body)
    assert resp.status_code == 403


def test_requires_may_name_the_charges_view(client, auth_header, analysed, data_dir):
    sql = "SELECT txn_id, amount FROM charges WHERE amount > $approval_limit"
    body = custom(analysed.id, name="Big", sql=sql, requires=["charges.amount", "gl_lines.amount"])
    resp = client.post("/api/rules/custom", headers=auth_header(), json=body)
    assert resp.status_code == 201, resp.text
    assert resp.json()["requires"] == ["gl_lines.amount"]


def test_the_model_never_sees_addresses_bank_or_tax_data(db, analysed, api_key, llm):
    llm["drafts"].append(lambda facts: RECORDED)
    nl_to_sql.answer(db, analysed, "two hotels")
    for file in ("employees", "vendors"):
        frame = pl.read_parquet(f"{analysed.parquet_path}/{file}.parquet")
        for column in nl_to_sql.PRIVATE & set(frame.columns):
            assert not [v for v in frame[column].drop_nulls() if v in llm["sent"][0]], column
