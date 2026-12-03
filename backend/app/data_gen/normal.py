"""A clean year of business: nothing here should trip a rule."""

from datetime import date

from app.data_gen.ledger import Ledger
from app.data_gen.reference import CITIES, EXPENSE_ACCOUNTS, MERCHANTS, raw_merchant

# Held back for the anomalies, so their history is exactly what gets injected.
RESERVED_VENDORS = 12

INVOICES_PER_EMPLOYEE_MONTH = 16
MILEAGE_RATE_CENTS = 67

# category -> (share of claims, low dollars, high dollars)
CLAIM_MIX = {
    "meals": (40, 8, 90),
    "rideshare": (15, 12, 75),
    "parking": (8, 8, 45),
    "fuel": (7, 25, 95),
    "lodging": (8, 95, 240),
    "airline": (5, 160, 900),
    "car_rental": (3, 70, 380),
    "mileage": (8, 0, 0),
    "office_supplies": (3, 10, 180),
    "software": (2, 8, 120),
    "training": (1, 30, 400),
}
ACCOUNT_FOR = {cat: code for code, (_, cats) in EXPENSE_ACCOUNTS.items() for cat in cats}


def month_days(ledger: Ledger) -> list[list[date]]:
    months: dict[tuple[int, int], list[date]] = {}
    for day in ledger.workdays:
        months.setdefault((day.year, day.month), []).append(day)
    return list(months.values())


def gl_activity(ledger: Ledger) -> None:
    rng, company = ledger.rng, ledger.company
    pool = [v for v in company.vendors[RESERVED_VENDORS:] if v["category"] != "rent"]
    landlords = [v for v in company.vendors[RESERVED_VENDORS:] if v["category"] == "rent"][:2]
    for days in month_days(ledger):
        quarter_end = days[0].month % 3 == 0
        total = len(company.employees) * INVOICES_PER_EMPLOYEE_MONTH * (1.2 if quarter_end else 0.9)
        weights = [3 if i >= len(days) - 3 else 1 for i in range(len(days))]  # month-end rush
        for day, weight in zip(days, weights, strict=True):
            count = min(round(total * weight / sum(weights)), len(pool))
            for vendor in rng.sample(pool, count):
                ledger.invoice(day, vendor, ledger.usual_cents(vendor))
        for landlord in landlords:  # same amount every month: legitimate and round
            ledger.invoice(days[0], landlord, round(landlord["median_cents"], -5))
        ledger.payroll(days[-1])
        ledger.journal(
            days[-1],
            "6800",
            rng.randint(1500, 9000),
            description="monthly bank charges",
            source="GL_MANUAL",
        )
    matched_reversals(ledger, len(company.employees) * company.months // 20)


def matched_reversals(ledger: Ledger, count: int) -> None:
    """Honest corrections: a negative entry that does have a matching original."""
    invoices = [j for j in ledger.journals if j[0]["vendor_id"] and j[0]["amount"] > 0]
    for lines in ledger.rng.sample(invoices, count):
        original = lines[0]
        later = [d for d in ledger.workdays if d > original["posting_date"]][:7]
        if not later:
            continue
        vendor = {"vendor_id": original["vendor_id"], "name": original["vendor_name"]}
        ledger.journal(
            ledger.rng.choice(later),
            original["gl_account"],
            -original["amount"],
            vendor=vendor,
            invoice=original["invoice_number"],
            description="reversal of posted invoice",
        )
        lines[0]["_reversed"] = True


def random_claim(ledger: Ledger, employee: dict, day: date, category: str) -> dict | None:
    rng = ledger.rng
    city = rng.choice(CITIES)
    km = None
    if category in ("lodging", "mileage"):
        taken = ledger.lodging_nights if category == "lodging" else ledger.mileage_days
        if (employee["employee_id"], day) in taken:
            return None
        taken.add((employee["employee_id"], day))
    if category == "mileage":
        km = float(rng.randint(15, int(ledger.company.policy.mileage_daily_cap_km * 0.8)))
        merchant, raw, cents = "Mileage", "MILEAGE CLAIM", round(km * MILEAGE_RATE_CENTS)
    else:
        _, low, high = CLAIM_MIX[category]
        merchant = rng.choice(MERCHANTS[category])
        raw = raw_merchant(rng, merchant, city)
        cents = rng.randint(low * 100, high * 100)
    return ledger.claim(
        employee,
        day,
        category,
        merchant,
        raw,
        cents,
        ACCOUNT_FOR[category],
        city=city,
        mileage_km=km,
    )


def expense_activity(ledger: Ledger) -> None:
    rng = ledger.rng
    categories = list(CLAIM_MIX)
    shares = [CLAIM_MIX[c][0] for c in categories]
    for days in month_days(ledger):
        for employee in ledger.company.employees:
            for category in rng.choices(categories, shares, k=rng.randint(8, 16)):
                random_claim(ledger, employee, rng.choice(days), category)


def normal_activity(ledger: Ledger) -> None:
    gl_activity(ledger)
    expense_activity(ledger)
