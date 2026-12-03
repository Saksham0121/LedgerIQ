"""Messy CSV and XLSX copies of the data, to exercise ingestion."""

import csv
import random
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import polars as pl
import xlsxwriter

# canonical column -> header as a finance export might name it
GL_HEADERS = {
    "txn_id": "Txn ID", "journal_id": "Journal", "posting_date": "Posting Dt",
    "posting_time": "Posted At", "entity": "Co", "business_unit": "BU", "department": "Dept",
    "cost_center": "CC", "gl_account": "Acct", "gl_account_name": "Acct Desc", "debit": "Dr",
    "credit": "Cr", "amount": "Amt", "currency": "Curr", "vendor_id": "Supplier #",
    "vendor_name": "Supplier", "description": "Memo", "created_by": "Entered By",
    "approved_by": "Approver", "invoice_number": "Inv No", "source_system": "Source",
}  # fmt: skip
# merchant_clean is left out on purpose: ingestion has to derive it
EXPENSE_HEADERS = {
    "claim_id": "Report Line", "employee_id": "Emp #", "employee_name": "Employee",
    "department": "Dept", "expense_date": "Trans Date", "submit_date": "Submitted",
    "merchant_raw": "Merchant", "merchant_category": "MCC Group", "amount": "Amt",
    "currency": "Curr", "gl_account": "GL Code", "expense_type": "Type", "city": "City",
    "receipt_present": "Receipt?", "approver_id": "Approved By", "mileage_km": "KM",
}  # fmt: skip
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%d-%b-%Y"]
MONEY_COLUMNS = {"amount", "debit", "credit"}
BLANK_ROWS = DUPLICATE_ROWS = 5


def _money_text(rng: random.Random, value: Decimal) -> str:
    plain = f"{abs(value):,.2f}"
    text = f"${plain}" if rng.random() < 0.7 else plain
    return f"({text})" if value < 0 else text


def _cell(rng: random.Random, column: str, value) -> str:
    if value is None:
        return ""
    if column in MONEY_COLUMNS:
        return _money_text(rng, value)
    if isinstance(value, date):
        return value.strftime(rng.choice(DATE_FORMATS))
    if isinstance(value, bool):
        return "Y" if value else "N"
    return str(value)


def messy_rows(
    frame: pl.DataFrame, headers: dict[str, str], size: int, seed: int
) -> list[list[str]]:
    """Header row plus a sample of the data with renamed columns, blanks and repeats."""
    rng = random.Random(seed)  # noqa: S311 (reproducible fake data, not cryptography)
    picked = sorted(rng.sample(range(frame.height), min(size, frame.height)))
    rows = [
        [_cell(rng, col, row[col]) for col in headers]
        for row in frame[picked].iter_rows(named=True)
    ]
    for row in rng.sample(rows, DUPLICATE_ROWS):
        rows.insert(rng.randrange(len(rows)), list(row))
    for _ in range(BLANK_ROWS):
        rows.insert(rng.randrange(len(rows)), [""] * len(headers))
    return [list(headers.values()), *rows]


def write_samples(frames: dict[str, pl.DataFrame], folder: Path, seed: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "messy_gl.csv").open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(messy_rows(frames["gl_lines"], GL_HEADERS, 2000, seed))

    options = {"strings_to_formulas": False, "strings_to_urls": False}
    with xlsxwriter.Workbook(folder / "messy_expenses.xlsx", options) as book:
        book.set_properties({"created": datetime(2026, 1, 1)})  # same seed, same bytes
        sheet = book.add_worksheet("Expenses")
        for number, row in enumerate(
            messy_rows(frames["expenses"], EXPENSE_HEADERS, 800, seed + 1)
        ):
            sheet.write_row(number, 0, row)
