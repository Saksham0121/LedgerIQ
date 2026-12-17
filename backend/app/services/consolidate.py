"""findings_raw -> one finding per transaction with a risk score -> cases to review.

risk = sum(weight x score) x severity multiplier x log10(exposure + 10)
weight = the detector's base weight (detector_weights table) x what reviewers taught it (feedback)
A case groups the findings for one entity (vendor or employee), one pattern (the detector that
contributes most) and one week. Its score is its best finding plus a bonus per extra finding.
"""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import polars as pl
import yaml
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from app.models import Case, Dataset, DetectorWeight, Feedback, Finding, FindingRaw, Suppression

WEIGHTS_FILE = Path(__file__).resolve().parents[2] / "config" / "weights.yaml"
SEVERITY = {"low": 1.0, "medium": 1.5, "high": 2.0}
CASE_BONUS, CASE_BONUS_CAP = 0.1, 0.5  # +10% per extra finding, at most +50%
# patterns about the entity itself, not one week: one case per entity
ENTITY_WIDE = {"benford", "R12"}
UNASSIGNED = "unassigned"
STATUS = {"confirm": "confirmed", "dismiss": "dismissed", "needs_info": "needs_info"}
# Feedback factor = (confirmed + PRIOR) / (dismissed + PRIOR), kept within the bounds: one
# dismissal costs a detector 1/6 of its weight, and no amount of them can zero it.
PRIOR, FACTOR_BOUNDS = 5, (0.25, 2.0)


@lru_cache
def default_weights() -> tuple[float, dict[str, float]]:
    config = yaml.safe_load(WEIGHTS_FILE.read_text())
    weights = {str(k): float(v) for k, v in config["weights"].items()}
    if config["default"] < 0 or any(w < 0 for w in weights.values()):
        raise ValueError(f"{WEIGHTS_FILE.name}: weights must not be negative")
    return float(config["default"]), weights


def sync_weights(db: Session, names: set[str]) -> dict[str, float]:
    """Weights for `names`, adding any detector the table hasn't seen yet."""
    default, seeded = default_weights()
    stored = {w.detector_name: w.weight for w in db.scalars(select(DetectorWeight))}
    new = [{"detector_name": n, "weight": seeded.get(n, default)} for n in names - stored.keys()]
    if new:
        db.execute(insert(DetectorWeight), new)
        stored |= {row["detector_name"]: row["weight"] for row in new}
    return stored


def feedback_counts(db: Session) -> dict[str, dict[str, int]]:
    """detector -> confirmed / dismissed, counting only the latest decision on each case."""
    latest: dict[object, Feedback] = {}
    for fb in db.scalars(select(Feedback).order_by(Feedback.id)):
        # re-runs keep case_id current; a case that is gone is told apart by its transactions
        latest[fb.case_id or (fb.dataset_id, tuple(fb.txn_ids))] = fb
    counts: dict[str, dict[str, int]] = {}
    for fb in latest.values():
        if fb.decision in ("confirm", "dismiss"):
            for name in fb.detectors:
                seen = counts.setdefault(name, {"confirm": 0, "dismiss": 0})
                seen[fb.decision] += 1
    return counts


def factor(seen: dict[str, int] | None) -> float:
    if not seen:
        return 1.0
    low, high = FACTOR_BOUNDS
    return min(high, max(low, (seen["confirm"] + PRIOR) / (seen["dismiss"] + PRIOR)))


def entities(folder: Path, txn_ids: pl.Series) -> pl.DataFrame:
    """txn_id -> entity (vendor, else the creator, for GL lines; employee for claims), day and
    department."""
    parts = []
    gl, claims = folder / "gl_lines.parquet", folder / "expenses.parquet"
    if gl.exists():
        frame = pl.scan_parquet(gl)
        parts.append(
            frame.select(
                "txn_id",
                entity=pl.coalesce("vendor_id", "created_by"),
                day=pl.col("posting_date"),
                department=_optional(frame, "department"),
            )
        )
    if claims.exists():
        frame = pl.scan_parquet(claims)
        parts.append(
            frame.select(
                txn_id="claim_id",
                entity="employee_id",
                day=pl.col("expense_date"),
                department=_optional(frame, "department"),
            )
        )
    if not parts:
        return pl.DataFrame(
            schema={
                "txn_id": pl.String,
                "entity": pl.String,
                "day": pl.Date,
                "department": pl.String,
            }
        )
    return (
        pl.concat(parts)
        .filter(pl.col("txn_id").is_in(txn_ids.implode()))
        .unique("txn_id", keep="first")
        .collect()
    )


ID_COLUMNS = {"gl_lines": "txn_id", "expenses": "claim_id"}


def transaction_rows(
    folder: Path, txn_ids: list[str], fields: dict[str, list[str]] | None = None
) -> dict[str, dict]:
    """txn_id -> its row from gl_lines or expenses (all columns, or `fields` per table)."""
    rows = {}
    for table, key in ID_COLUMNS.items():
        path = folder / f"{table}.parquet"
        if not path.exists() or not txn_ids:
            continue
        frame = pl.scan_parquet(path)
        columns = list(frame.collect_schema())
        wanted = [c for c in (fields or {}).get(table, columns) if c in columns]
        found = frame.filter(pl.col(key).is_in(txn_ids)).select(wanted).collect()
        rows |= {r[key]: r | {"table": table} for r in found.iter_rows(named=True)}
    return rows


def _optional(frame: pl.LazyFrame, column: str) -> pl.Expr:
    return pl.col(column) if column in frame.collect_schema() else pl.lit(None, pl.String)


def _worst(column: str = "severity") -> pl.Expr:
    rank = pl.col(column).replace_strict(SEVERITY, return_dtype=pl.Float64)
    return pl.col(column).sort_by(rank).last()


def score(raw: pl.DataFrame, weights: dict[str, float]) -> pl.DataFrame:
    """One row per txn_id: risk_score, exposure, detectors (strongest first) and pattern."""
    multiplier = pl.col("severity").replace_strict(SEVERITY, return_dtype=pl.Float64)
    weighted = raw.with_columns(
        part=pl.col("detector_name").replace_strict(weights, return_dtype=pl.Float64)
        * pl.col("score"),
        multiplier=multiplier,
    ).sort("txn_id", "part", "detector_name", descending=[False, True, False])
    return (
        weighted.group_by("txn_id", maintain_order=True)
        .agg(
            weighted=pl.col("part").sum(),
            multiplier=pl.col("multiplier").max(),
            severity=_worst(),
            exposure=pl.col("exposure").max(),
            detectors=pl.col("detector_name").unique(maintain_order=True),
        )
        .with_columns(
            risk_score=pl.col("weighted")
            * pl.col("multiplier")
            * (pl.col("exposure") + 10).log10(),
            pattern=pl.col("detectors").list.first(),
        )
        .drop("weighted", "multiplier")
    )


def group(findings: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Add a case number to each finding; return (findings, cases)."""
    keyed = findings.with_columns(
        week=pl.when(pl.col("pattern").is_in(list(ENTITY_WIDE)))
        .then(None)
        .otherwise(pl.col("day").dt.truncate("1w"))
    )
    keys = ["pattern", "entity", "week"]
    cases = (
        keyed.group_by(keys)
        .agg(
            best=pl.col("risk_score").max(),
            count=pl.len(),
            exposure=pl.col("exposure").sum(),
            severity=_worst(),
            department=pl.col("department").drop_nulls().mode().sort().first(),
        )
        .with_columns(
            risk_score=pl.col("best")
            * (1 + pl.min_horizontal(CASE_BONUS * (pl.col("count") - 1), CASE_BONUS_CAP)),
        )
        .sort("risk_score", "pattern", "entity", descending=[True, False, False], nulls_last=True)
        .with_row_index("case_no")
    )
    return keyed.join(cases.select(*keys, "case_no"), on=keys, nulls_equal=True), cases


def _money(value: float) -> Decimal:
    return Decimal(str(round(value, 2)))


def run(db: Session, dataset: Dataset) -> dict[str, int]:
    """Rebuild the dataset's findings and cases from its findings_raw."""
    if not dataset.parquet_path:
        raise ValueError(f"dataset {dataset.id} has no Parquet files yet")
    rows = db.execute(
        select(
            FindingRaw.txn_id,
            FindingRaw.detector_name,
            FindingRaw.score,
            FindingRaw.severity,
            FindingRaw.exposure,
        ).where(FindingRaw.dataset_id == dataset.id)
    ).all()
    schema = {
        "txn_id": pl.String,
        "detector_name": pl.String,
        "score": pl.Float64,
        "severity": pl.String,
        "exposure": pl.Float64,
    }
    raw = pl.DataFrame([tuple(r) for r in rows], schema=schema, orient="row")
    raw = raw.join(
        entities(Path(dataset.parquet_path), raw["txn_id"].unique()), on="txn_id", how="left"
    ).with_columns(pl.col("entity").fill_null(UNASSIGNED))

    suppressed = pl.DataFrame(
        db.execute(select(Suppression.entity, Suppression.pattern)).all(),
        schema={"entity": pl.String, "detector_name": pl.String},
        orient="row",
    )
    kept = raw.join(suppressed, on=["entity", "detector_name"], how="anti")

    if kept.is_empty():
        findings = cases = kept  # a clean dataset: nothing to score
    else:
        counts = feedback_counts(db)
        base = sync_weights(db, set(kept["detector_name"].unique()))
        weights = {name: w * factor(counts.get(name)) for name, w in base.items()}
        findings = score(kept, weights).join(
            kept.select("txn_id", "entity", "day", "department").unique("txn_id"), on="txn_id"
        )
        findings, cases = group(findings)

    db.execute(delete(Finding).where(Finding.dataset_id == dataset.id))
    db.execute(delete(Case).where(Case.dataset_id == dataset.id))
    case_ids = []
    if cases.height:
        case_ids = db.scalars(
            insert(Case).returning(Case.id, sort_by_parameter_order=True),
            [
                {
                    "dataset_id": dataset.id,
                    "pattern": c["pattern"],
                    "severity": c["severity"],
                    "department": c["department"] and c["department"][:100],
                    "entity": c["entity"][:200],
                    "risk_score": round(c["risk_score"], 4),
                    "exposure": _money(c["exposure"]),
                }
                for c in cases.iter_rows(named=True)
            ],
        ).all()
        db.execute(
            insert(Finding),
            [
                {
                    "dataset_id": dataset.id,
                    "txn_id": f["txn_id"],
                    "case_id": case_ids[f["case_no"]],
                    "risk_score": round(f["risk_score"], 4),
                    "exposure": _money(f["exposure"]),
                    "detectors": f["detectors"],
                }
                for f in findings.iter_rows(named=True)
            ],
        )
    carry_over_reviews(db, dataset)
    db.commit()
    return {
        "raw": raw.height,
        "suppressed": raw.height - kept.height,
        "findings": findings.height,
        "cases": len(case_ids),
    }


def carry_over_reviews(db: Session, dataset: Dataset) -> None:
    """Cases were just rebuilt: point each decision at the case that now holds its transactions,
    and give that case the latest decision as its status."""
    case_of = dict(
        db.execute(
            select(Finding.txn_id, Finding.case_id).where(Finding.dataset_id == dataset.id)
        ).all()
    )
    status: dict[int, str] = {}
    for fb in db.scalars(
        select(Feedback).where(Feedback.dataset_id == dataset.id).order_by(Feedback.id)
    ):
        fb.case_id = next((case_of[t] for t in fb.txn_ids if t in case_of), None)
        if fb.case_id is not None:
            status[fb.case_id] = STATUS[fb.decision]
    for case_id, value in status.items():
        db.execute(update(Case).where(Case.id == case_id).values(status=value))
