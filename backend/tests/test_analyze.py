"""One API call runs every detector, ranks cases and evaluates them on the demo company."""

from sqlalchemy import select

from app.models import Case, Dataset, EvalResult, Finding
from app.services import analyze


def job_of(client, headers, job_id):
    return client.get(f"/api/jobs/{job_id}", headers=headers).json()


def demo(client, headers, queue) -> int:
    started = client.post("/api/datasets/demo", headers=headers).json()
    queue.run_all()
    return started["dataset_id"]


def test_analyze_runs_the_whole_pipeline(client, auth_header, queue, data_dir, db):
    headers = auth_header("reviewer")
    dataset_id = demo(client, headers, queue)
    resp = client.post(f"/api/datasets/{dataset_id}/analyze", headers=headers)
    assert resp.status_code == 202, resp.text
    queue.run_all()
    job = job_of(client, headers, resp.json()["job_id"])
    assert (job["status"], job["progress"]) == ("finished", 100), job

    assert db.get(Dataset, dataset_id).status == "analyzed"
    cases = db.scalars(select(Case).where(Case.dataset_id == dataset_id)).all()
    assert len(cases) > 50
    assert db.scalar(select(Finding).where(Finding.case_id.is_(None)).limit(1)) is None
    result = db.scalar(select(EvalResult).where(EvalResult.dataset_id == dataset_id))
    assert result.metrics["weighted_beats_union"]
    assert result.metrics["combined"]["weighted"]["precision@50"] >= 0.9
    assert (data_dir / "models" / str(dataset_id) / "isolation_forest.joblib").exists()


def test_analyze_needs_ingested_data(client, auth_header, db, queue):
    headers = auth_header()
    dataset = Dataset(name="empty", status="uploaded")
    db.add(dataset)
    db.commit()
    resp = client.post(f"/api/datasets/{dataset.id}/analyze", headers=headers)
    assert resp.status_code == 409
    assert queue.jobs == []


def test_viewers_cannot_start_an_analysis(client, auth_header):
    assert client.post("/api/datasets/1/analyze", headers=auth_header("viewer")).status_code == 403


def test_a_failing_step_fails_the_job_but_not_the_dataset(
    client, auth_header, queue, data_dir, db, monkeypatch
):
    headers = auth_header()
    dataset_id = demo(client, headers, queue)

    def broken(db, dataset):
        raise RuntimeError("secret internals")

    steps = [
        (name, broken if name == "statistics" else fn, done) for name, fn, done in analyze.STEPS
    ]
    monkeypatch.setattr(analyze, "STEPS", steps)
    started = client.post(f"/api/datasets/{dataset_id}/analyze", headers=headers).json()
    try:
        queue.run_all()
    except RuntimeError:
        pass
    job = job_of(client, headers, started["job_id"])
    assert job["status"] == "failed" and job["progress"] == 30
    assert job["error"] == "Analysis failed at statistics (RuntimeError); see the worker log"
    db.expire_all()
    assert db.get(Dataset, dataset_id).status == "ready"
