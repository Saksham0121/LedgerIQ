"""Assemble the company, plant the anomalies, build canonical frames and self-check them."""

from decimal import Decimal

import polars as pl

from app.core.policy import get_policy
from app.data_gen.anomalies import Injector
from app.data_gen.ledger import Ledger
from app.data_gen.normal import normal_activity
from app.data_gen.reference import build_company
from app.data_gen.statistical import statistical
from app.services.schema import MONEY, SCHEMAS

ANOMALY_TYPES = [f"R{n}" for n in range(1, 16)] + [
    "STAT_PEER_EXTREME",
    "STAT_FREQ_BURST",
    "STAT_ROUND_AMOUNT",
    "STAT_BENFORD",
]
MIN_PER_TYPE = 3
LABEL_SCHEMA = {"txn_id": pl.String, "anomaly_type": pl.String, "exposure_amount": MONEY}


def _money(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-2)


def _frame(name: str, rows: list[dict]) -> pl.DataFrame:
    schema = SCHEMAS[name]
    return pl.DataFrame([{col: row[col] for col in schema} for row in rows], schema=schema)


def generate(employees: int = 50, months: int = 12, seed: int = 42) -> dict[str, pl.DataFrame]:
    if not (20 <= employees <= 100 and 6 <= months <= 36 and employees * months >= 300):
        raise ValueError("need 20-100 employees, 6-36 months and employees x months >= 300")
    company = build_company(seed, employees, months, get_policy())
    ledger = Ledger(company)
    normal_activity(ledger)
    injector = Injector(ledger)
    injector.rules()
    statistical(injector)

    labels: list[dict] = []

    def label(row: dict, row_id: str) -> None:
        for kind, cents in row.get("_labels", ()):
            labels.append(
                {"txn_id": row_id, "anomaly_type": kind, "exposure_amount": _money(cents)}
            )

    # ids follow date order, so a planted row cannot be spotted from its id
    gl_rows = []
    ordered = sorted(ledger.journals, key=lambda j: (j[0]["posting_date"], j[0]["posting_time"]))
    for number, lines in enumerate(ordered, 1):
        for position, line in enumerate(lines, 1):
            cents = line["amount"]
            row = line | {
                "journal_id": f"JE-{number:06d}",
                "txn_id": f"GL-{number:06d}-{position}",
                "debit": _money(max(cents, 0)),
                "credit": _money(max(-cents, 0)),
                "amount": _money(cents),
            }
            gl_rows.append(row)
            label(line, row["txn_id"])

    claim_rows = []
    ordered = sorted(ledger.claims, key=lambda c: (c["submit_date"], c["employee_id"]))
    for number, claim in enumerate(ordered, 1):
        row = claim | {"claim_id": f"EX-{number:06d}", "amount": _money(claim["amount"])}
        claim_rows.append(row)
        label(claim, row["claim_id"])

    return {
        "gl_lines": _frame("gl_lines", gl_rows),
        "expenses": _frame("expenses", claim_rows),
        "vendors": _frame("vendors", company.vendors),
        "employees": _frame("employees", company.employees),
        "coa": _frame("coa", company.coa),
        "labels": pl.DataFrame(labels, schema=LABEL_SCHEMA),
    }


def self_check(frames: dict[str, pl.DataFrame]) -> float:
    """Raise if the data set is unfit for scoring detectors. Returns the anomaly rate."""
    gl, claims, labels = frames["gl_lines"], frames["expenses"], frames["labels"]
    problems = []
    unbalanced = gl.group_by("journal_id").agg(pl.col("amount").sum()).filter(pl.col("amount") != 0)
    if unbalanced.height:
        problems.append(f"{unbalanced.height} journals do not balance")
    ids = pl.concat([gl["txn_id"], claims["claim_id"]])
    if ids.is_duplicated().any():
        problems.append("duplicate transaction ids")
    if not labels["txn_id"].is_in(ids.implode()).all():
        problems.append("labels point at missing rows")
    counts = dict(labels["anomaly_type"].value_counts().iter_rows())
    short = [kind for kind in ANOMALY_TYPES if counts.get(kind, 0) < MIN_PER_TYPE]
    if short:
        problems.append(f"fewer than {MIN_PER_TYPE} examples of {', '.join(short)}")
    rate = labels["txn_id"].n_unique() / ids.len()
    if not 0.005 <= rate <= 0.02:
        problems.append(f"anomaly rate {rate:.2%} is outside 0.5-2%")
    if problems:
        raise ValueError("self-check failed: " + "; ".join(problems))
    return rate
