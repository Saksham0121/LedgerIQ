"""Isolation Forest over the transaction features, with SHAP reasons for every flagged row."""

from pathlib import Path

import joblib
import numpy as np
import polars as pl
import shap
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Dataset
from app.services import features
from app.services.detect import findings, stats

DETECTOR = "ml"
NAME = "isolation_forest"
SEED = 42
TREES = 200
TOP_SHARE = 0.01  # the most unusual 1% become findings
REASONS = 3
RARE = 0.05  # a department, account or category under 5% of rows counts as rare


def _who(row: dict) -> str:
    return "vendor's" if row["source"] == "gl" else "employee's"


def _count(row: dict, count: int, days: int) -> str:
    who = _who(row)[:-2]
    if count == 1:
        return f"the only transaction from this {who} in {days} days"
    return f"{count} transactions from this {who} in {days} days"


def _share(what: str, value, share: float) -> str:
    if share < RARE:
        return f"{what} {value} is rare here ({share:.1%} of transactions)"
    return f"unusual for {what} {value}"


# feature -> sentence, from the transaction (row) and its feature values (f)
SENTENCES = {
    "log_amount": lambda row, f: f"amount {row['amount']:,.2f} is far from this data's usual range",
    "peer_z": lambda row, f: (
        f"amount {row['amount'] / row['peer_median']:.1f}x its peer group's "
        f"typical ({row['peer_median']:,.2f})"
    ),
    "ratio_to_entity_median": lambda row, f: (
        f"amount {f['ratio_to_entity_median']:.1f}x this {_who(row)} typical"
    ),
    "hour": lambda row, f: f"posted at {int(f['hour']):02d}:00",
    "weekday": lambda row, f: f"dated on a {row['day']:%A}",
    "day_of_month": lambda row, f: f"dated day {int(f['day_of_month'])} of the month",
    "days_to_month_end": lambda row, f: (
        f"dated {int(f['days_to_month_end'])} days before month end"
    ),
    "is_weekend": lambda row, f: "dated on a weekend" if f["is_weekend"] else "dated on a weekday",
    "vendor_age_days": lambda row, f: f"vendor was {int(f['vendor_age_days'])} days old",
    "count_7d": lambda row, f: _count(row, int(f["count_7d"]), 7),
    "count_30d": lambda row, f: _count(row, int(f["count_30d"]), 30),
    "gl_category_mismatch": lambda row, f: (
        "merchant category doesn't fit the account"
        if f["gl_category_mismatch"]
        else "merchant category fits the account"
    ),
    "is_round": lambda row, f: "round amount" if f["is_round"] else "amount isn't round",
    "receipt_present": lambda row, f: "receipt attached" if f["receipt_present"] else "no receipt",
    "freq_department": lambda row, f: _share("department", row["department"], f["freq_department"]),
    "freq_gl_account": lambda row, f: _share("account", row["gl_account"], f["freq_gl_account"]),
    "freq_category": lambda row, f: _share("category", row["category"], f["freq_category"]),
}


def fit(matrix: np.ndarray, seed: int = SEED) -> tuple[IsolationForest, np.ndarray]:
    """Train the forest and return 0-1 scores (1 = most unusual row in this dataset)."""
    model = IsolationForest(n_estimators=TREES, random_state=seed, n_jobs=1).fit(matrix)
    raw = -model.score_samples(matrix)
    spread = raw.max() - raw.min()
    return model, (raw - raw.min()) / spread if spread > 0 else np.zeros(len(raw))


def explain(model: IsolationForest, rows: np.ndarray) -> np.ndarray:
    """SHAP values per row and feature. Negative values push the row towards "anomaly"
    (they shorten its path through the trees)."""
    return np.asarray(shap.TreeExplainer(model).shap_values(rows))


def detect(items: pl.DataFrame, seed: int = SEED) -> tuple[IsolationForest, list[dict]]:
    table = features.build(items)
    matrix = table.select(features.FEATURES).to_numpy()
    model, scores = fit(matrix, seed)
    cut = np.quantile(scores, 1 - TOP_SHARE)
    flagged = np.flatnonzero(scores >= cut)
    values = explain(model, matrix[flagged])
    by_id = {row["txn_id"]: row for row in items.iter_rows(named=True)}
    hits = []
    for i, contributions in zip(flagged, values, strict=True):
        f = dict(zip(features.FEATURES, matrix[i], strict=True))
        row = by_id[table["txn_id"][int(i)]]
        top = [j for j in np.argsort(contributions)[:REASONS] if contributions[j] < 0]
        reasons = [SENTENCES[features.FEATURES[j]](row, f) for j in top]
        hits.append(
            {
                "txn_id": row["txn_id"],
                "score": round(float(scores[i]), 4),
                "severity": "medium",
                "exposure": round(row["amount"], 2),
                "details": {
                    "reasons": reasons,
                    "top_features": {
                        features.FEATURES[j]: round(float(contributions[j]), 4) for j in top
                    },
                },
            }
        )
    return model, hits


def model_dir(dataset_id: int) -> Path:
    return get_settings().data_dir / "models" / str(dataset_id)


def run(db: Session, dataset: Dataset) -> int:
    """Fit the forest on a ready dataset, save it, and replace the dataset's ML findings."""
    if not dataset.parquet_path:
        raise ValueError(f"dataset {dataset.id} has no Parquet files yet")
    items = stats.transactions(Path(dataset.parquet_path))
    if items.height < 2 * int(1 / TOP_SHARE):
        hits = []  # too few rows for "the most unusual 1%" to mean anything
    else:
        model, hits = detect(items)
        folder = model_dir(dataset.id)
        folder.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"model": model, "features": features.FEATURES, "seed": SEED},
            folder / "isolation_forest.joblib",
        )
    findings.replace(db, dataset.id, DETECTOR, {NAME: hits})
    return len(hits)
