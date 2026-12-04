"""Catch rate of each rule against the planted labels of the synthetic company.

Run: python -m app.services.detect.rule_report
"""

import tempfile
from pathlib import Path

import polars as pl

from app.core.policy import get_policy
from app.data_gen.generate import generate
from app.services.detect import rules_engine
from app.services.enrich import enrich


def synthetic_run(folder: Path) -> tuple[pl.DataFrame, dict[str, list[dict]], dict[str, dict]]:
    """Generate the demo company into `folder`, enrich it like ingest does and run every rule."""
    frames = generate()
    labels = frames.pop("labels")
    # drop the generator's clean merchant names so enrichment has to rebuild them
    frames["expenses"] = frames["expenses"].with_columns(
        pl.lit(None, pl.String).alias("merchant_clean"),
        pl.lit(None, pl.String).alias("merchant_category"),
    )
    for kind, frame in enrich(frames).items():
        frame.write_parquet(folder / f"{kind}.parquet")
    found, summary = rules_engine.evaluate(folder, rules_engine.load_rules(), get_policy())
    return labels, found, summary


def score(labels: pl.DataFrame, found: dict[str, list[dict]], summary: dict) -> list[dict]:
    """Per rule: planted, caught, catch rate, flagged, and false alarms (flags on clean rows)."""
    labelled = set(labels["txn_id"])
    rows = []
    for rule, status in summary.items():
        flagged = {h["txn_id"] for h in found.get(rule, [])}
        planted = set(labels.filter(pl.col("anomaly_type") == rule)["txn_id"])
        caught = len(planted & flagged)
        rows.append(
            {
                "rule": rule,
                "planted": len(planted),
                "caught": caught,
                "catch_rate": caught / len(planted) if planted else None,
                "flagged": len(flagged),
                "false_alarms": len(flagged - labelled),
                "status": "ok" if "hits" in status else next(iter(status.values())),
            }
        )
    return rows


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        labels, found, summary = synthetic_run(Path(tmp))
    rows = score(labels, found, summary)
    print(f"{'rule':<10}{'planted':>8}{'caught':>8}{'catch':>8}{'flagged':>9}{'false':>7}  status")
    for r in rows:
        rate = "-" if r["catch_rate"] is None else f"{r['catch_rate']:.0%}"
        print(
            f"{r['rule']:<10}{r['planted']:>8}{r['caught']:>8}{rate:>8}"
            f"{r['flagged']:>9}{r['false_alarms']:>7}  {r['status']}"
        )
    planted = sum(r["planted"] for r in rows)
    caught = sum(r["caught"] for r in rows)
    print(f"{'total':<10}{planted:>8}{caught:>8}{caught / planted:>8.0%}")


if __name__ == "__main__":
    main()
