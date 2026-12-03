"""Canonical data model every upload is mapped to (main plan, Section 6)."""

import polars as pl

MONEY = pl.Decimal(18, 2)

SCHEMAS: dict[str, dict[str, pl.DataType]] = {
    "gl_lines": {
        "txn_id": pl.String,
        "journal_id": pl.String,
        "posting_date": pl.Date,
        "posting_time": pl.Time,
        "entity": pl.String,
        "business_unit": pl.String,
        "department": pl.String,
        "cost_center": pl.String,
        "gl_account": pl.String,
        "gl_account_name": pl.String,
        "debit": MONEY,
        "credit": MONEY,
        "amount": MONEY,
        "currency": pl.String,
        "vendor_id": pl.String,
        "vendor_name": pl.String,
        "description": pl.String,
        "created_by": pl.String,
        "approved_by": pl.String,
        "invoice_number": pl.String,
        "source_system": pl.String,
    },
    "expenses": {
        "claim_id": pl.String,
        "employee_id": pl.String,
        "employee_name": pl.String,
        "department": pl.String,
        "expense_date": pl.Date,
        "submit_date": pl.Date,
        "merchant_raw": pl.String,
        "merchant_clean": pl.String,
        "merchant_category": pl.String,
        "amount": MONEY,
        "currency": pl.String,
        "gl_account": pl.String,
        "expense_type": pl.String,
        "city": pl.String,
        "receipt_present": pl.Boolean,
        "approver_id": pl.String,
        "mileage_km": pl.Float64,
    },
    "vendors": {
        "vendor_id": pl.String,
        "name": pl.String,
        "address": pl.String,
        "bank_account_hash": pl.String,
        "tax_id": pl.String,
        "created_date": pl.Date,
    },
    "employees": {
        "employee_id": pl.String,
        "name": pl.String,
        "department": pl.String,
        "manager_id": pl.String,
        "address": pl.String,
        "bank_account_hash": pl.String,
    },
    "coa": {
        "gl_account": pl.String,
        "name": pl.String,
        "type": pl.String,
        "expected_categories": pl.List(pl.String),
    },
}

# What an upload must provide; everything else is optional and rules that need it are skipped.
REQUIRED_COLUMNS: dict[str, tuple[str, ...]] = {
    "gl_lines": ("txn_id", "posting_date", "gl_account", "amount"),
    "expenses": ("claim_id", "employee_id", "expense_date", "merchant_raw", "amount"),
    "vendors": ("vendor_id", "name"),
    "employees": ("employee_id", "name"),
    "coa": ("gl_account", "name"),
}
