"""Match a file's headers to canonical column names."""

import re
from difflib import SequenceMatcher

from app.services.schema import REQUIRED_COLUMNS, SCHEMAS

MIN_CONFIDENCE = 0.8

# Header spellings seen in finance exports, already normalized (see `normalize`).
SYNONYMS = {
    "txn_id": ["transactionid", "txnno", "lineid", "entryid", "documentlineid"],
    "journal_id": ["journal", "journalno", "journalentry", "jeno", "documentno", "voucherno"],
    "posting_date": ["postingdt", "postdate", "gldate", "documentdate", "entrydate", "date"],
    "posting_time": ["postedat", "posttime", "entrytime", "time"],
    "entity": ["co", "company", "companycode", "legalentity"],
    "business_unit": ["bu", "segment"],
    "department": ["dept", "departmentname"],
    "cost_center": ["cc", "costcentre", "costctr"],
    "gl_account": ["acct", "account", "accountno", "glcode", "glaccountno", "accountcode"],
    "gl_account_name": ["acctdesc", "accountname", "accountdescription", "glname"],
    "debit": ["dr", "debitamount"],
    "credit": ["cr", "creditamount"],
    "amount": ["amt", "netamount", "value", "transactionamount", "amountlocal", "total"],
    "currency": ["curr", "ccy", "currencycode"],
    "vendor_id": ["supplierno", "vendorno", "supplierid", "vendorcode"],
    "vendor_name": ["supplier", "vendor", "suppliername", "payee"],
    "description": ["memo", "narration", "linedescription", "details"],
    "created_by": ["enteredby", "preparedby", "createdbyuser", "user"],
    "approved_by": ["approver", "approvedbyuser", "authorizedby"],
    "invoice_number": ["invno", "invoiceno", "invoice", "invoiceref", "reference"],
    "source_system": ["source", "sourcemodule"],
    "claim_id": ["reportline", "claimno", "expenseid", "lineno", "reportid"],
    "employee_id": ["empno", "empid", "employeeno", "staffid"],
    "employee_name": ["employee", "empname", "claimant"],
    "expense_date": ["transdate", "transactiondate", "purchasedate", "date"],
    "submit_date": ["submitted", "submittedon", "submissiondate"],
    "merchant_raw": ["merchant", "merchantname", "vendor", "payee"],
    "merchant_category": ["mccgroup", "mcc", "category", "mccdescription"],
    "expense_type": ["type", "expensecategory"],
    "city": ["location"],
    "receipt_present": ["receipt", "hasreceipt", "receiptattached"],
    "approver_id": ["approvedby", "approver", "managerapproval"],
    "mileage_km": ["km", "distancekm", "mileage", "distance"],
    "name": ["vendorname", "suppliername", "employeename", "accountname", "fullname"],
    "address": ["street", "streetaddress"],
    "bank_account_hash": ["bankhash", "bankaccount", "iban", "accountnumberhash"],
    "tax_id": ["taxno", "vatno", "ein", "tin"],
    "created_date": [
        "createdon",
        "datecreated",
        "vendorsince",
        "onboarded",
        "onboardingdate",
        "onboardeddate",
    ],
    "manager_id": ["manager", "managerno", "supervisorid"],
    "type": ["accounttype", "class"],
    "expected_categories": ["categories", "expectedmcc"],
}
# synonyms that only make sense for one kind of file
EXTRA_SYNONYMS = {
    "vendors": {"vendor_id": ["id"], "name": ["vendor", "supplier"]},
    "employees": {"employee_id": ["id"], "name": ["employee"]},
    "coa": {"gl_account": ["code"], "name": ["description"]},
}


def normalize(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower().replace("#", " no "))


def _score(header: str, column: str, kind: str) -> float:
    names = [
        normalize(column),
        *SYNONYMS.get(column, []),
        *EXTRA_SYNONYMS.get(kind, {}).get(column, []),
    ]
    if header in names:
        # the canonical name itself beats a synonym when two headers compete
        return 1.0 if header == names[0] else 0.95
    best = max(SequenceMatcher(None, header, name).ratio() for name in names)
    return round(best * 0.9, 2)  # a near miss never looks as sure as a known spelling


def suggest(headers: list[str], kind: str) -> list[dict]:
    """One entry per source header; each canonical column is suggested at most once."""
    scored = sorted(
        (
            (_score(normalize(header), column, kind), -position, header, column)
            for position, header in enumerate(headers)
            for column in SCHEMAS[kind]
            if normalize(header)
        ),
        reverse=True,
    )
    chosen: dict[str, tuple[str, float]] = {}
    used: set[str] = set()
    for score, _, header, column in scored:
        if score >= MIN_CONFIDENCE * 0.9 and header not in chosen and column not in used:
            chosen[header] = (column, score)
            used.add(column)
    return [
        {
            "source": header,
            "target": chosen.get(header, (None, 0.0))[0],
            "confidence": chosen.get(header, (None, 0.0))[1],
        }
        for header in headers
    ]


def missing_required(kind: str, targets: set[str]) -> list[str]:
    if {"debit", "credit"} <= targets:
        targets = targets | {"amount"}  # cleaning derives it
    return [column for column in REQUIRED_COLUMNS[kind] if column not in targets]


def check(kind: str, headers: list[str], mapping: dict[str, str]) -> list[str]:
    """Problems with a user's confirmed mapping (empty list = fine)."""
    problems = []
    if unknown := sorted(set(mapping) - set(headers)):
        problems.append(f"{kind}: no such column(s) in the file: {', '.join(unknown)}")
    targets = list(mapping.values())
    if invalid := sorted(set(targets) - set(SCHEMAS[kind])):
        problems.append(f"{kind}: not canonical column(s): {', '.join(invalid)}")
    if repeated := sorted({t for t in targets if targets.count(t) > 1}):
        problems.append(f"{kind}: mapped more than once: {', '.join(repeated)}")
    if missing := missing_required(kind, set(targets)):
        problems.append(f"{kind}: required column(s) not mapped: {', '.join(missing)}")
    return problems
