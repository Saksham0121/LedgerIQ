import pytest

from app.core.config import get_settings
from app.data_gen.export import EXPENSE_HEADERS, GL_HEADERS
from app.services.ingest import mapping
from app.services.schema import SCHEMAS


@pytest.mark.parametrize(
    ("kind", "headers"), [("gl_lines", GL_HEADERS), ("expenses", EXPENSE_HEADERS)]
)
def test_every_messy_header_is_mapped(kind, headers):
    suggested = {c["source"]: c["target"] for c in mapping.suggest(list(headers.values()), kind)}
    assert suggested == {source: column for column, source in headers.items()}


@pytest.mark.parametrize("kind", list(SCHEMAS))
def test_canonical_names_map_to_themselves(kind):
    result = mapping.suggest(list(SCHEMAS[kind]), kind)
    assert all(c["source"] == c["target"] and c["confidence"] == 1.0 for c in result)


def test_unrelated_headers_are_left_alone_and_typos_are_forgiven():
    result = mapping.suggest(["Posting Datte", "Favourite Colour", ""], "gl_lines")
    assert [c["target"] for c in result] == ["posting_date", None, None]
    assert result[0]["confidence"] < 0.95


def test_check_reports_every_problem():
    problems = mapping.check("gl_lines", ["a", "b"], {"a": "amount", "b": "amount", "z": "nope"})
    text = "; ".join(problems)
    for expected in ("no such column", "not canonical", "more than once", "posting_date"):
        assert expected in text
    debit_credit = {
        "a": "txn_id",
        "b": "posting_date",
        "c": "gl_account",
        "d": "debit",
        "e": "credit",
    }
    assert mapping.check("gl_lines", list(debit_credit), debit_credit) == []


def test_suggestion_and_confirm_endpoints(client, auth_header, queue, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    headers = auth_header()
    csv = "Txn ID;Posting Dt;Acct;Amt\n1;2025-01-02;6100;10,00\n".encode("utf-16")
    dataset_id = client.post(
        "/api/datasets/upload", headers=headers, files={"file": ("g.csv", csv)}
    ).json()["id"]

    got = client.get(f"/api/datasets/{dataset_id}/mapping-suggestion", headers=headers).json()
    columns = got["files"]["gl_lines"]["columns"]
    assert got["files"]["gl_lines"]["missing_required"] == []
    confirmed = {c["source"]: c["target"] for c in columns}
    url = f"/api/datasets/{dataset_id}/mapping"
    assert client.post(url, headers=headers, json={"mapping": {}}).status_code == 422
    assert client.post(url, headers=headers, json={"mapping": {"gl_lines": {}}}).status_code == 422
    ok = client.post(url, headers=headers, json={"mapping": {"gl_lines": confirmed}})
    assert ok.status_code == 202, ok.text
    assert client.get("/api/datasets/999/mapping-suggestion", headers=headers).status_code == 404
