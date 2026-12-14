"""API -> queue -> worker -> Parquet, the way a user would drive it."""

import polars as pl
import pytest
from redis.exceptions import ConnectionError as RedisDown

from app.core.config import get_settings
from app.data_gen.export import write_samples
from app.data_gen.generate import generate
from app.services.ingest import clean
from app.services.ingest import job as ingest_job
from app.services.schema import SCHEMAS


@pytest.fixture(autouse=True)
def data_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path / "data")
    return tmp_path / "data"


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    write_samples(generate(), folder, seed=42)
    return folder


def upload_and_confirm(client, headers, files: dict):
    """Upload kind -> (name, bytes), accept the suggested mapping, return the mapping response."""
    dataset_id = None
    for kind, file in files.items():
        data = {"kind": kind} | ({"dataset_id": str(dataset_id)} if dataset_id else {})
        resp = client.post("/api/datasets/upload", headers=headers, files={"file": file}, data=data)
        assert resp.status_code == 201, resp.text
        dataset_id = resp.json()["id"]
    url = f"/api/datasets/{dataset_id}"
    suggestion = client.get(f"{url}/mapping-suggestion", headers=headers).json()["files"]
    confirmed = {
        kind: {c["source"]: c["target"] for c in info["columns"] if c["target"]}
        for kind, info in suggestion.items()
    }
    return client.post(f"{url}/mapping", headers=headers, json={"mapping": confirmed})


def job_of(client, headers, job_id):
    return client.get(f"/api/jobs/{job_id}", headers=headers).json()


def test_messy_files_become_canonical_parquet(client, auth_header, queue, samples, data_dir):
    headers = auth_header("reviewer")
    resp = upload_and_confirm(
        client,
        headers,
        {
            kind: (name, (samples / name).read_bytes())
            for kind, name in (("gl_lines", "messy_gl.csv"), ("expenses", "messy_expenses.xlsx"))
        },
    )
    assert resp.status_code == 202, resp.text
    started = resp.json()
    assert job_of(client, headers, started["job_id"])["status"] == "queued"
    # nothing may change under a job that is waiting to run
    again = client.post(
        "/api/datasets/upload",
        headers=headers,
        files={"file": ("x.csv", b"a\n1\n")},
        data={"dataset_id": str(started["dataset_id"])},
    )
    assert again.status_code == 409

    queue.run_all()
    done = job_of(client, headers, started["job_id"])
    assert (done["status"], done["progress"], done["error"]) == ("finished", 100, None)
    folder = data_dir / "parquet" / str(started["dataset_id"])
    for kind, rows in (("gl_lines", 2005), ("expenses", 805)):
        frame = pl.read_parquet(folder / f"{kind}.parquet")
        assert dict(frame.schema) == SCHEMAS[kind] | clean.EXTRA_SCHEMA
        assert frame.height == rows

    report = client.get(f"/api/datasets/{started['dataset_id']}/quality", headers=headers).json()
    assert report["status"] == "ready"
    gl, claims = report["files"]["gl_lines"], report["files"]["expenses"]
    # the problems planted in the samples
    assert gl["rows_read"] == 2010 and gl["blank_rows_removed"] == 5
    assert gl["exact_duplicate_rows"] == claims["exact_duplicate_rows"] == 5
    assert gl["negative_amounts"] > 0
    assert claims["columns_not_provided"] == ["merchant_clean"]
    assert claims["nulls"]["mileage_km"] > 0
    assert report["unmapped_gl_accounts"] is None  # no chart of accounts was uploaded


def test_demo_dataset_needs_no_upload(client, auth_header, queue, data_dir):
    headers = auth_header()
    resp = client.post("/api/datasets/demo", headers=headers)
    assert resp.status_code == 202, resp.text
    queue.run_all()
    started = resp.json()
    assert job_of(client, headers, started["job_id"])["status"] == "finished"
    folder = data_dir / "parquet" / str(started["dataset_id"])
    assert sorted(p.stem for p in folder.glob("*.parquet")) == sorted([*SCHEMAS, "labels"])
    report = client.get(f"/api/datasets/{started['dataset_id']}/quality", headers=headers).json()
    assert report["unmapped_gl_accounts"] == {"gl_lines": [], "expenses": []}


def test_a_broken_file_fails_the_job_with_a_readable_message(client, auth_header, queue):
    headers = auth_header()
    ragged = b"Txn ID,Posting Dt,Acct,Amt\n1,2025-01-02,6100,5,EXTRA,FIELDS\n"
    started = upload_and_confirm(client, headers, {"gl_lines": ("g.csv", ragged)}).json()
    with pytest.raises(ValueError):
        queue.run_all()
    failed = job_of(client, headers, started["job_id"])
    assert failed["status"] == "failed"
    assert failed["error"].startswith("Could not read g.csv")


def test_queue_outage_is_reported_and_does_not_leave_a_stuck_job(client, auth_header, monkeypatch):
    class Down:
        def enqueue(self, *args, **kwargs):
            raise RedisDown("no redis")

    monkeypatch.setattr(ingest_job, "get_queue", Down)
    headers = auth_header()
    assert client.post("/api/datasets/demo", headers=headers).status_code == 503
    assert job_of(client, headers, 1)["status"] == "failed"


def test_roles_and_unknown_ids(client, auth_header):
    viewer = auth_header("viewer")
    assert client.post("/api/datasets/demo", headers=viewer).status_code == 403
    assert client.post("/api/datasets/demo").status_code == 401
    assert client.get("/api/jobs/1").status_code == 401
    assert client.get("/api/jobs/999", headers=viewer).status_code == 404


def test_accounts_missing_from_the_chart_are_listed(client, auth_header, queue):
    headers = auth_header()
    gl = b"txn_id,posting_date,gl_account,amount\n1,2025-01-02,6100,5\n2,2025-01-02,9999,5\n"
    coa = b"gl_account,name\n6100,Travel\n"
    started = upload_and_confirm(
        client, headers, {"gl_lines": ("g.csv", gl), "coa": ("c.csv", coa)}
    ).json()
    url = f"/api/datasets/{started['dataset_id']}/quality"
    assert client.get(url, headers=headers).status_code == 404  # not ingested yet
    queue.run_all()
    assert client.get(url, headers=headers).json()["unmapped_gl_accounts"] == {"gl_lines": ["9999"]}


def test_same_ids_in_both_files_stay_apart(client, auth_header, queue, data_dir):
    """Ledger and claims exports are often both numbered 1, 2, 3..."""
    headers = auth_header()
    gl = b"txn_id,posting_date,gl_account,amount,department\n1,2025-01-02,6100,5,Ops\n"
    claims = (
        b"claim_id,employee_id,expense_date,merchant_raw,amount,department\n"
        b"1,E1,2025-01-02,Netflix,70,HR\n2,E1,2025-01-03,Netflix,70,HR\n"
    )
    files = {"gl_lines": ("g.csv", gl), "expenses": ("e.csv", claims)}
    started = upload_and_confirm(client, headers, files).json()
    queue.run_all()
    url = f"/api/datasets/{started['dataset_id']}"
    report = client.get(f"{url}/quality", headers=headers).json()
    assert report["files"]["expenses"]["ids_also_in_ledger"] == 1

    client.post(f"{url}/analyze", headers=headers)
    queue.run_all()
    cases = client.get(f"/api/cases?dataset_id={started['dataset_id']}", headers=headers).json()
    netflix = [c for c in cases["items"] if c["pattern"] == "R8"]
    assert {c["department"] for c in netflix} == {"HR"}
    detail = client.get(f"/api/cases/{netflix[0]['id']}", headers=headers).json()
    assert {f["transaction"]["table"] for f in detail["findings"]} == {"expenses"}
    assert {f["txn_id"] for f in detail["findings"]} == {"EXP:1", "EXP:2"}


@pytest.mark.parametrize(
    "rows",
    [
        "".join(f"{'X' * 90}{i},2025-03-01,6100,50,{'D' * 130}\n" for i in range(3)),  # long values
        "",  # header only
        "1,2025-03-01,6100,-50,Ops\n",  # no money going out
        '1,2025-03-01,6100,"1.234,56",Ops\n',  # every row dropped
    ],
)
def test_odd_but_valid_files_can_be_analysed(client, auth_header, queue, data_dir, rows):
    headers = auth_header()
    text = "txn_id,posting_date,gl_account,amount,department\n" + rows
    started = upload_and_confirm(client, headers, {"gl_lines": ("g.csv", text.encode())}).json()
    queue.run_all()
    note = job_of(client, headers, started["job_id"])["note"]
    assert (note is not None) == ("1.234" in rows)
    run = client.post(f"/api/datasets/{started['dataset_id']}/analyze", headers=headers).json()
    queue.run_all()
    job = job_of(client, headers, run["job_id"])
    assert job["status"] == "finished", job["error"]


def test_loading_data_again_clears_the_old_results(client, auth_header, queue, data_dir):
    headers = auth_header()
    gl = b"txn_id,posting_date,gl_account,amount\n1,2025-03-01,6100,50\n"  # a Saturday: R9
    started = upload_and_confirm(client, headers, {"gl_lines": ("g.csv", gl)}).json()
    url = f"/api/datasets/{started['dataset_id']}"
    queue.run_all()
    client.post(f"{url}/analyze", headers=headers)
    queue.run_all()
    assert client.get(f"{url}/overview", headers=headers).json()["kpis"]["cases"] == 1
    mapping = {c: c for c in ("txn_id", "posting_date", "gl_account", "amount")}
    body = {"mapping": {"gl_lines": mapping}}
    assert client.post(f"{url}/mapping", headers=headers, json=body).status_code == 202
    queue.run_all()
    view = client.get(f"{url}/overview", headers=headers).json()
    assert view["dataset"]["status"] == "ready" and view["kpis"]["cases"] == 0


def test_a_second_file_joins_the_dataset_and_the_first_mapping_is_kept(client, auth_header, queue):
    headers = auth_header()
    gl = b"txn_id,posting_date,gl_account,amount,note\n1,2025-01-02,6100,5,hi\n"
    started = upload_and_confirm(client, headers, {"gl_lines": ("g.csv", gl)}).json()
    url = f"/api/datasets/{started['dataset_id']}"
    queue.run_all()
    chosen = {"txn_id": "txn_id", "posting_date": "posting_date", "gl_account": "gl_account"}
    chosen |= {"amount": "amount", "note": "description"}
    client.post(f"{url}/mapping", headers=headers, json={"mapping": {"gl_lines": chosen}})
    queue.run_all()

    resp = client.post(
        "/api/datasets/upload",
        headers=headers,
        files={"file": ("v.csv", b"vendor_id,name\nV1,Acme\n")},
        data={"dataset_id": str(started["dataset_id"]), "kind": "vendors"},
    )
    assert resp.status_code == 201
    files = client.get(f"{url}/mapping-suggestion", headers=headers).json()["files"]
    assert set(files) == {"gl_lines", "vendors"}
    assert {c["source"]: c["target"] for c in files["gl_lines"]["columns"]} == chosen
