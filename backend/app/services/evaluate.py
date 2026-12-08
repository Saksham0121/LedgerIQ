"""How well the detectors rank the planted anomalies, measured the way an auditor works:
with a review budget. Runs only when the dataset has labels (the synthetic company)."""

from pathlib import Path

import polars as pl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dataset, EvalResult, Finding, FindingRaw

KS = (50, 100, 200)
BUDGET = 0.02  # an auditor reviews about 2% of transactions
TABLES = ("gl_lines", "expenses")


def ranking_metrics(order: list[str], truth: dict[str, float], total: int) -> dict:
    """`order` is txn_ids best first; `truth` maps each planted txn_id to its $ exposure."""
    budget = max(1, round(total * BUDGET))
    hits = sum(t in truth for t in order)
    metrics = {
        "flagged": len(order),
        "precision": round(hits / len(order), 4) if order else 0.0,
        "review_budget": budget,
    }
    for k in KS:
        top = [t for t in order[:k] if t in truth]
        metrics[f"precision@{k}"] = round(len(top) / k, 4)
        metrics[f"dollars@{k}"] = round(sum(truth[t] for t in top), 2)
    found = sum(t in truth for t in order[:budget])
    metrics["recall@budget"] = round(found / len(truth), 4) if truth else 0.0
    metrics["recall"] = round(hits / len(truth), 4) if truth else 0.0
    return metrics


def evaluate(raw: pl.DataFrame, findings: pl.DataFrame, labels: pl.DataFrame, total: int) -> dict:
    """Metrics per detector (ranked by its own score), for the weighted risk score, and for
    a plain union of all detectors (ranked by how many fired), which is the baseline to beat."""
    truth = dict(
        labels.group_by("txn_id").agg(pl.col("exposure_amount").cast(pl.Float64).max()).iter_rows()
    )
    detectors = {}
    for (name,), hits in raw.group_by("detector_name"):
        order = hits.sort(["score", "exposure", "txn_id"], descending=[True, True, False]).unique(
            "txn_id", keep="first", maintain_order=True
        )
        detectors[name] = ranking_metrics(order["txn_id"].to_list(), truth, total)
    weighted = findings.sort(["risk_score", "txn_id"], descending=[True, False])
    union = (
        raw.group_by("txn_id")
        .agg(fired=pl.col("detector_name").n_unique())
        .sort(["fired", "txn_id"], descending=[True, False])
    )
    combined = {
        "weighted": ranking_metrics(weighted["txn_id"].to_list(), truth, total),
        "union": ranking_metrics(union["txn_id"].to_list(), truth, total),
    }
    return {
        "planted": len(truth),
        "transactions": total,
        "detectors": dict(sorted(detectors.items())),
        "combined": combined,
        "weighted_beats_union": all(
            combined["weighted"][f"precision@{k}"] >= combined["union"][f"precision@{k}"]
            for k in KS
        ),
    }


def run(db: Session, dataset: Dataset) -> dict | None:
    """Evaluate the dataset's findings against its labels and store the result."""
    folder = Path(dataset.parquet_path or "")
    if not (folder / "labels.parquet").exists():
        return None
    labels = pl.read_parquet(folder / "labels.parquet")
    total = sum(
        pl.scan_parquet(folder / f"{t}.parquet").select(pl.len()).collect().item()
        for t in TABLES
        if (folder / f"{t}.parquet").exists()
    )
    raw = pl.DataFrame(
        db.execute(
            select(
                FindingRaw.txn_id, FindingRaw.detector_name, FindingRaw.score, FindingRaw.exposure
            ).where(FindingRaw.dataset_id == dataset.id)
        ).all(),
        schema={
            "txn_id": pl.String,
            "detector_name": pl.String,
            "score": pl.Float64,
            "exposure": pl.Float64,
        },
        orient="row",
    )
    findings = pl.DataFrame(
        db.execute(
            select(Finding.txn_id, Finding.risk_score).where(Finding.dataset_id == dataset.id)
        ).all(),
        schema={"txn_id": pl.String, "risk_score": pl.Float64},
        orient="row",
    )
    metrics = evaluate(raw, findings, labels, total)
    db.add(EvalResult(dataset_id=dataset.id, metrics=metrics))
    db.commit()
    return metrics
