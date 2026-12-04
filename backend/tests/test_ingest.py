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


def test_demo_dataset_needs_no_upload(client, auth_header, queue, data_dir):
    headers = auth_header()
    resp = client.post("/api/datasets/demo", headers=headers)
    assert resp.status_code == 202, resp.text
    queue.run_all()
    started = resp.json()
    assert job_of(client, headers, started["job_id"])["status"] == "finished"
    folder = data_dir / "parquet" / str(started["dataset_id"])
    assert sorted(p.stem for p in folder.glob("*.parquet")) == sorted([*SCHEMAS, "labels"])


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
