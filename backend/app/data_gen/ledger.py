"""Rows for the ledger and expense claims. Money is held in integer cents until export.

A journal is a pair [expense line, offset line] that always balances.
"""

from datetime import date, time, timedelta

from app.data_gen.reference import (
    CASH,
    COST_CENTERS,
    CURRENCY,
    DEPARTMENTS,
    ENTITY,
    EXPENSE_ACCOUNTS,
    PAYABLES,
    SALARIES,
    START,
    VENDOR_CATEGORIES,
    Company,
)

HOLIDAYS = {(1, 1), (7, 4), (12, 25)}
ACCOUNT_NAMES = {code: name for code, (name, _) in EXPENSE_ACCOUNTS.items()} | {
    CASH: "Cash",
    PAYABLES: "Accounts Payable",
}


def is_workday(day: date) -> bool:
    return day.weekday() < 5 and (day.month, day.day) not in HOLIDAYS


class Ledger:
    def __init__(self, company: Company):
        self.company = company
        self.rng = company.rng
        self.journals: list[list[dict]] = []
        self.claims: list[dict] = []
        self.invoiced: set[tuple[str, date]] = set()  # one invoice per vendor per day
        self.lodging_nights: set[tuple[str, date]] = set()
        self.mileage_days: set[tuple[str, date]] = set()
        self._invoice_seq: dict[str, int] = {}
        self.finance = [e["employee_id"] for e in company.employees if e["department"] == "Finance"]
        days = (START + timedelta(d) for d in range((company.end - START).days + 1))
        self.workdays = [d for d in days if is_workday(d)]

    # -- GL -------------------------------------------------------------------

    def office_time(self) -> time:
        return time(self.rng.randint(8, 17), self.rng.randrange(60), self.rng.randrange(60))

    def next_invoice(self, vendor_id: str) -> str:
        number = self._invoice_seq.get(vendor_id, 1000) + 1
        self._invoice_seq[vendor_id] = number
        return f"INV-{number:05d}"

    def journal(
        self,
        day: date,
        account: str,
        cents: int,
        *,
        vendor: dict | None = None,
        invoice: str | None = None,
        description: str = "",
        department: str | None = None,
        source: str = "AP",
    ) -> list[dict]:
        """Post `cents` to an expense account (negative = reversal) against AP or cash."""
        department = department or self.rng.choice(list(DEPARTMENTS))
        creator, approver = self.rng.sample(self.finance, 2)
        if vendor and cents > 0 and invoice is None:
            invoice = self.next_invoice(vendor["vendor_id"])
        if vendor and cents > 0:
            self.invoiced.add((vendor["vendor_id"], day))
        shared = {
            "posting_date": day,
            "posting_time": self.office_time(),
            "entity": ENTITY,
            "business_unit": DEPARTMENTS[department],
            "department": department,
            "cost_center": COST_CENTERS[department],
            "currency": CURRENCY,
            "vendor_id": vendor and vendor["vendor_id"],
            "vendor_name": vendor and vendor["name"],
            "description": description,
            "created_by": creator,
            "approved_by": approver,
            "invoice_number": invoice,
            "source_system": source,
        }
        offset = PAYABLES if vendor else CASH
        lines = [
            shared | {"gl_account": code, "gl_account_name": ACCOUNT_NAMES[code], "amount": signed}
            for code, signed in ((account, cents), (offset, -cents))
        ]
        self.journals.append(lines)
        return lines

    def invoice(self, day: date, vendor: dict, cents: int, invoice: str | None = None) -> list:
        category = vendor["category"]
        return self.journal(
            day,
            VENDOR_CATEGORIES[category][0],
            cents,
            vendor=vendor,
            invoice=invoice,
            description=f"{category.replace('_', ' ')} invoice",
        )

    def usual_cents(self, vendor: dict) -> int:
        """An everyday amount for this vendor, kept out of the just-below-limit band."""
        limit = round(self.company.policy.approval_limit * 100)
        floor = round(limit * (1 - self.company.policy.just_below_pct))
        cents = round(vendor["median_cents"] * self.rng.lognormvariate(0, 0.35))
        return cents + limit - floor + 100 if floor <= cents < limit else cents

    def free_day(self, vendor_id: str, after: date | None = None, within: int = 0) -> date | None:
        """A workday on which this vendor has no invoice yet."""
        days = [
            d
            for d in self.workdays
            if (vendor_id, d) not in self.invoiced
            and (after is None or after < d <= after + timedelta(days=within))
        ]
        return self.rng.choice(days) if days else None

    # -- Expenses -------------------------------------------------------------

    def claim(
        self,
        employee: dict,
        day: date,
        category: str,
        merchant: str,
        merchant_raw: str,
        cents: int,
        account: str,
        *,
        city: str,
        mileage_km: float | None = None,
        submit_after: int | None = None,
    ) -> dict:
        wait = submit_after if submit_after is not None else self.rng.randint(1, 45)
        row = {
            "employee_id": employee["employee_id"],
            "employee_name": employee["name"],
            "department": employee["department"],
            "expense_date": day,
            "submit_date": day + timedelta(days=wait),
            "merchant_raw": merchant_raw,
            "merchant_clean": merchant,
            "merchant_category": category,
            "amount": cents,
            "currency": CURRENCY,
            "gl_account": account,
            "expense_type": category,
            "city": city,
            "receipt_present": self.rng.random() < 0.95,
            # the top of the org has no manager: Finance signs off
            "approver_id": employee["manager_id"] or self.finance[0],
            "mileage_km": mileage_km,
        }
        self.claims.append(row)
        return row

    def payroll(self, day: date) -> None:
        for department in DEPARTMENTS:
            headcount = sum(e["department"] == department for e in self.company.employees)
            if headcount:
                self.journal(
                    day,
                    SALARIES,
                    round(headcount * 8200 * 100 * self.rng.uniform(0.98, 1.02)),
                    department=department,
                    description=f"{department} payroll",
                    source="PAYROLL",
                )
