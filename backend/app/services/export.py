"""Excel and PDF reports of an analysed dataset. The worker writes them to DATA_DIR/exports."""

import logging
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import xlsxwriter
from fpdf import FPDF
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.redis import get_queue
from app.models import Case, CaseExplanation, Dataset, Finding, Job
from app.services import insights
from app.services.detect import rules_engine
from app.services.ingest.job import fail, progress

log = logging.getLogger(__name__)
TASK = "app.workers.tasks.export_dataset"
TIMEOUT = 600
FORMATS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}
DISCLAIMER = (
    "These are potential anomalies requiring business validation. A flag means a transaction is "
    "worth a look, not that it is an error or fraud."
)
# the statistical and ML detectors; rules take their titles from their SQL files
DETECTORS = {
    "isolation_forest": "Unusual mix of features (ML)",
    "peer_z": "Far above its peers",
    "frequency": "Burst of activity",
    "round_amount": "Unusual round amount",
    "benford": "Digits break Benford's law",
    "dept_drift": "Department spending jump",
}
TOP_CASES = 20
LISTS = [
    ("Why it was flagged", "why_flagged"),
    ("Possible innocent reasons", "possible_innocent_reasons"),
]


def path_of(job_id: int, fmt: str) -> Path:
    return get_settings().data_dir / "exports" / f"{job_id}.{fmt}"


def start(db: Session, dataset: Dataset, fmt: str) -> Job:
    """Record the job, then queue it. Raises RedisError if the queue is unreachable."""
    job = Job(type="export", dataset_id=dataset.id, note=fmt)
    db.add(job)
    db.commit()
    try:
        get_queue().enqueue(TASK, job.id, job_timeout=TIMEOUT)
    except RedisError:
        fail(db, job, "The job queue is unavailable")
        raise
    return job


def run(job_id: int) -> None:
    with Session(get_engine()) as db:
        job = db.get(Job, job_id)
        if job is None:
            log.warning("export job %s no longer exists", job_id)
            return
        job.status, job.started_at = "running", datetime.now(UTC)
        progress(db, job, 10)
        target = path_of(job.id, job.note)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            dataset = db.get(Dataset, job.dataset_id)
            (write_xlsx if job.note == "xlsx" else write_pdf)(db, dataset, target)
            job.status, job.finished_at = "finished", datetime.now(UTC)
            db.commit()
        except Exception as error:
            db.rollback()
            target.unlink(missing_ok=True)
            fail(db, job, f"The export failed ({type(error).__name__}); see the worker log")
            raise


def labels() -> dict[str, str]:
    return {r.name: r.title for r in rules_engine.all_rules() if r.title} | DETECTORS


def cases(db: Session, dataset: Dataset, limit: int | None = None) -> list[dict]:
    """Cases, riskiest first, with their transaction count and explanation."""
    names = labels()
    count = select(Finding.case_id, func.count().label("n")).group_by(Finding.case_id).subquery()
    query = (
        select(Case, CaseExplanation.explanation, count.c.n)
        .outerjoin(CaseExplanation, CaseExplanation.case_id == Case.id)
        .outerjoin(count, count.c.case_id == Case.id)
        .where(Case.dataset_id == dataset.id)
        .order_by(Case.risk_score.desc(), Case.id)
        .limit(limit)
    )
    rows = []
    for case, explanation, n in db.execute(query):
        pattern = names.get(case.pattern, case.pattern)
        rows.append(
            {
                "case": case.id,
                "title": (explanation or {}).get("title") or f"{pattern}: {case.entity}",
                "pattern": pattern,
                "entity": case.entity,
                "department": case.department,
                "severity": case.severity,
                "risk_score": round(case.risk_score, 2),
                "money_at_risk": float(case.exposure),
                "transactions": n or 0,
                "status": case.status,
                "explanation": explanation,
            }
        )
    return rows


def transactions(db: Session, dataset: Dataset) -> pl.DataFrame:
    """Every flagged transaction with the fields a reviewer looks at first."""
    names = labels()
    flagged = pl.DataFrame(
        [
            (f.txn_id, f.case_id, round(f.risk_score, 2), float(f.exposure), f.detectors)
            for f in db.scalars(select(Finding).where(Finding.dataset_id == dataset.id))
        ],
        schema=["transaction", "case", "risk_score", "money_at_risk", "detectors"],
        orient="row",
    )
    if flagged.is_empty():
        return flagged
    flagged = flagged.with_columns(
        checks=pl.col("detectors").list.eval(pl.element().replace(names)).list.join(", ")
    ).drop("detectors")
    folder = Path(dataset.parquet_path)
    sources = {
        "gl_lines": ("General ledger", "txn_id", "posting_date", "vendor_name", "description"),
        "expenses": ("Expense claim", "claim_id", "expense_date", "employee_name", "merchant_raw"),
    }
    parts = []
    for table, (source, key, day, who, what) in sources.items():
        path = folder / f"{table}.parquet"
        if not path.exists():
            continue
        frame = pl.scan_parquet(path)
        columns = frame.collect_schema()

        def col(name: str, kind=pl.String, columns=columns) -> pl.Expr:
            return pl.col(name).cast(kind) if name in columns else pl.lit(None, kind)

        parts.append(
            frame.filter(pl.col(key).is_in(flagged["transaction"].implode()))
            .select(
                transaction=pl.col(key),
                source=pl.lit(source),
                date=col(day, pl.Date),
                amount=col("amount", pl.Float64),
                currency=col("currency"),
                who=col(who),
                account=col("gl_account"),
                description=col(what),
            )
            .collect()
        )
    details = pl.concat(parts) if parts else pl.DataFrame({"transaction": []}, {"transaction": str})
    return flagged.join(details, on="transaction", how="left").sort(
        "risk_score", "transaction", descending=[True, False]
    )


def summary(db: Session, dataset: Dataset, overview: dict | None = None) -> list[tuple]:
    k = (overview or insights.overview(db, dataset))["kpis"]
    return [
        ("Dataset", dataset.name),
        ("Generated", datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")),
        ("Transactions", k["transactions"]),
        ("Total spend", k["spend"]),
        ("Flagged transactions", k["findings"]),
        ("Cases to review", k["cases"]),
        ("Money at risk", k["at_risk"]),
        ("Open cases", k["open_cases"]),
        ("High-severity cases", k["high_severity_cases"]),
    ]


def write_xlsx(db: Session, dataset: Dataset, target: Path) -> None:
    case_rows = [
        {k: v for k, v in c.items() if k != "explanation"}
        | {"summary": (c["explanation"] or {}).get("explanation")}
        for c in cases(db, dataset)
    ]
    with xlsxwriter.Workbook(target) as book:
        bold = book.add_format({"bold": True})
        money = book.add_format({"num_format": "#,##0.00"})
        sheet = book.add_worksheet("Summary")
        sheet.set_column(0, 0, 24)
        sheet.set_column(1, 1, 40)
        sheet.write(0, 0, "LedgerIQ anomaly report", book.add_format({"bold": True, "size": 14}))
        for row, (label, value) in enumerate(summary(db, dataset), start=2):
            sheet.write(row, 0, label, bold)
            sheet.write(row, 1, value, money if isinstance(value, float) else None)
        sheet.write(row + 2, 0, DISCLAIMER)
        frames = {
            "Cases": pl.DataFrame(case_rows, infer_schema_length=None),
            "Transactions": transactions(db, dataset),
        }
        for name, frame in frames.items():
            if frame.is_empty():
                book.add_worksheet(name).write(0, 0, "Nothing was flagged.")
                continue
            frame.rename(lambda c: c.replace("_", " ").capitalize()).write_excel(
                book,
                worksheet=name,
                autofit=True,
                autofilter=True,
                freeze_panes=(1, 0),
                float_precision=2,
                header_format={"bold": True},
            )


# shortcut: the built-in PDF fonts only cover Latin-1, so other characters are swapped or dropped;
# embed a TTF font (e.g. DejaVu Sans) if reports need other scripts.
SWAPS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"',
                       "–": "-", "—": "-", "…": "...", "•": "-",
                       "→": "->", "≥": ">=", "≤": "<=", "×": "x"})  # fmt: skip


def latin(text: object) -> str:
    return str(text).translate(SWAPS).encode("latin-1", "replace").decode("latin-1")


def money(value: float) -> str:
    return f"${value:,.2f}"


class Report(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(110)
        self.cell(0, 6, f"LedgerIQ - potential anomalies requiring business validation - page "
                  f"{self.page_no()}")  # fmt: skip

    def heading(self, text: str, size: int = 15) -> None:
        self.set_font("Helvetica", "B", size)
        self.set_text_color(20)
        self.multi_cell(0, size * 0.5, latin(text), new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def text(self, text: str, size: int = 10, style: str = "", color: int = 40) -> None:
        self.set_font("Helvetica", style, size)
        self.set_text_color(color)
        self.multi_cell(0, size * 0.5, latin(text), new_x="LMARGIN", new_y="NEXT")

    def bullets(self, items: list[str]) -> None:
        for item in items:
            self.text(f"- {item}")


def write_pdf(db: Session, dataset: Dataset, target: Path) -> None:
    pdf = Report(format="A4")
    pdf.set_title(f"LedgerIQ report: {latin(dataset.name)}")
    pdf.set_auto_page_break(True, margin=18)
    overview = insights.overview(db, dataset)
    facts = summary(db, dataset, overview)

    pdf.add_page()
    pdf.ln(60)
    pdf.heading("LedgerIQ anomaly report", 24)
    pdf.text(dataset.name, 14, "B")
    pdf.text(f"Generated {facts[1][1]}", 10, color=90)
    pdf.ln(20)
    pdf.text(DISCLAIMER, 11, "I")

    pdf.add_page()
    pdf.heading("Key figures")
    for label, value in facts[2:]:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(60, 7, label)
        pdf.set_font("Helvetica", size=10)
        shown = money(value) if isinstance(value, float) else f"{value:,}"
        pdf.cell(0, 7, shown, new_x="LMARGIN", new_y="NEXT")
    names = labels()
    for title, key in (
        ("By check", "at_risk_by_detector"),
        ("By department", "at_risk_by_department"),
    ):
        if not overview[key]:
            continue
        pdf.ln(6)
        pdf.heading(f"Money at risk {title.lower()}", 12)
        for row in overview[key][:8]:
            pdf.set_font("Helvetica", size=10)
            pdf.cell(90, 6, latin(names.get(row["name"], row["name"]))[:55])
            pdf.cell(40, 6, money(row["exposure"]), align="R")
            pdf.cell(0, 6, f"{row['cases']:,} cases", align="R", new_x="LMARGIN", new_y="NEXT")

    top = cases(db, dataset, TOP_CASES)
    pdf.add_page()
    pdf.heading(f"The {len(top)} riskiest cases" if top else "No cases: nothing was flagged")
    for number, case in enumerate(top, start=1):
        if pdf.get_y() > pdf.h - 70:
            pdf.add_page()
        pdf.heading(f"{number}. {case['title']}", 12)
        pdf.text(
            f"{case['severity'].title()} severity - risk {case['risk_score']} - "
            f"{money(case['money_at_risk'])} at risk - {case['transactions']} transaction(s) - "
            f"{case['entity']}"
            + (f" - {case['department']}" if case["department"] else "")
            + f" - {case['status'].replace('_', ' ')}",
            9,
            color=90,
        )
        found = case["explanation"]
        if found:
            pdf.ln(1)
            pdf.text(found.get("explanation", ""))
            for label, key in LISTS:
                if found.get(key):
                    pdf.text(label, 10, "B")
                    pdf.bullets(found[key])
            if found.get("suggested_next_step"):
                pdf.text(f"Next step: {found['suggested_next_step']}", 10, "I")
        else:
            pdf.text(f"Flagged by: {case['pattern']}. No AI explanation was written for it.")
        pdf.ln(4)

    pdf.add_page()
    pdf.heading("How LedgerIQ finds these")
    for title, body in METHOD:
        pdf.text(title, 11, "B")
        pdf.text(body)
        pdf.ln(2)
    pdf.output(str(target))


METHOD = [
    ("Rules", "SQL checks for known patterns: duplicate payments and claims, split purchases, "
     "amounts just below an approval limit, self-approved entries, vendors that match an "
     "employee, prohibited merchants and more. Each needs certain columns and is skipped when "
     "the data lacks them."),
    ("Statistics", "Amounts far above what is typical for similar transactions, bursts of "
     "activity, unusual round amounts, sudden jumps in a department's spending and first digits "
     "that break Benford's law."),
    ("Machine learning", "An Isolation Forest scores how unusual each transaction's mix of "
     "features is; SHAP values say which features made it stand out."),
    ("Scoring and cases", "Each check has a weight. A transaction's risk is the weighted sum of "
     "its hits, scaled by severity and by the money involved. Findings for the same vendor or "
     "employee, pattern and week form one case. Reviewers' confirm and dismiss decisions adjust "
     "the weights at the next analysis."),
    ("Explanations", "For the riskiest cases a language model writes a plain-English summary "
     "from the facts on the case only. Names and IDs are masked before they are sent."),
    ("Limits", "Results depend on the data provided and its column mapping. A missing column "
     "switches off the checks that need it. Every case needs a person to validate it."),
]  # fmt: skip
