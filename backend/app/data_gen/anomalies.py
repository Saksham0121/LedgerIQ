"""One injector per rule (R1-R15). Every planted row is marked, so detectors can be scored."""

from datetime import time, timedelta

from app.data_gen.ledger import Ledger
from app.data_gen.normal import MILEAGE_RATE_CENTS, RESERVED_VENDORS, random_claim
from app.data_gen.reference import CITIES, MERCHANTS, MISC, PROHIBITED_MERCHANTS, raw_merchant

# Reserved vendor slots (the first RESERVED_VENDORS of the list never get normal traffic)
GHOST_VENDORS = slice(0, 3)
NEW_VENDORS = slice(3, 11)
BENFORD_VENDOR = 11

# anomalies planted for a 50-person, 12-month company
BASE_EMPLOYEE_MONTHS = 600


def mark(row: dict, kind: str, cents: int) -> None:
    row.setdefault("_labels", []).append((kind, abs(cents)))


class Injector:
    def __init__(self, ledger: Ledger):
        self.ledger = ledger
        self.rng = ledger.rng
        self.company = ledger.company
        self.policy = ledger.company.policy
        self.limit = round(self.policy.approval_limit * 100)
        self.scale = len(self.company.employees) * self.company.months / BASE_EMPLOYEE_MONTHS
        self.regular = self.company.vendors[RESERVED_VENDORS:]
        self.vendor_by_id = {v["vendor_id"]: v for v in self.company.vendors}
        self.taken: set[int] = set()  # rows already used by an anomaly

    def count(self, base: int) -> int:
        return max(3, round(base * self.scale))

    def take_invoices(self, number: int, below_limit: bool = False) -> list[list[dict]]:
        """Distinct clean vendor invoices, never handed out twice."""
        candidates = [
            lines
            for lines in self.ledger.journals
            if lines[0]["vendor_id"]
            and lines[0]["amount"] > 0
            and id(lines) not in self.taken
            and "_reversed" not in lines[0]
            and "_labels" not in lines[0]
            and self.vendor_by_id[lines[0]["vendor_id"]]["category"] != "rent"
            # leave a month after it for the duplicate to land in
            and lines[0]["posting_date"] <= self.company.end - timedelta(days=45)
            and (not below_limit or lines[0]["amount"] < self.limit)
        ]
        chosen = self.rng.sample(candidates, number)
        self.taken.update(id(lines) for lines in chosen)
        return chosen

    def take_claims(self, number: int, *categories: str) -> list[dict]:
        candidates = [
            c
            for c in self.ledger.claims
            if c["merchant_category"] in categories
            and id(c) not in self.taken
            and "_labels" not in c
        ]
        chosen = self.rng.sample(candidates, number)
        self.taken.update(id(c) for c in chosen)
        return chosen

    def regular_vendor(self, max_median: int | None = None) -> dict:
        return self.rng.choice(
            [
                v
                for v in self.regular
                if v["category"] != "rent"
                and (max_median is None or v["median_cents"] <= max_median)
            ]
        )

    def new_claim(self, category: str = "meals") -> dict:
        employee = self.rng.choice(self.company.employees)
        claim = None
        while claim is None:
            day = self.rng.choice(self.ledger.workdays)
            claim = random_claim(self.ledger, employee, day, category)
        return claim

    # -- rules ----------------------------------------------------------------

    def r1_r2_duplicate_payments(self) -> None:
        for kind, number in (("R1", self.count(6)), ("R2", self.count(6))):
            for lines in self.take_invoices(number):
                original = lines[0]
                vendor = self.vendor_by_id[original["vendor_id"]]
                day = self.ledger.free_day(
                    vendor["vendor_id"],
                    original["posting_date"],
                    self.policy.duplicate_window_days,
                )
                invoice = original["invoice_number"]
                if kind == "R2":
                    invoice = invoice.replace("-", "")
                copy = self.ledger.invoice(day, vendor, original["amount"], invoice)
                self.taken.add(id(copy))
                mark(copy[0], kind, original["amount"])

    def r3_duplicate_claims(self) -> None:
        for original in self.take_claims(self.count(8), "meals", "rideshare", "parking", "fuel"):
            copy = dict(original)
            copy["merchant_raw"] = raw_merchant(self.rng, copy["merchant_clean"], copy["city"])
            copy["submit_date"] += timedelta(days=self.rng.randint(3, 20))
            self.ledger.claims.append(copy)
            self.taken.add(id(copy))
            mark(copy, "R3", copy["amount"])

    def r4_two_hotels_same_night(self) -> None:
        for first in self.take_claims(self.count(6), "lodging"):
            merchant = self.rng.choice(
                [m for m in MERCHANTS["lodging"] if m != first["merchant_clean"]]
            )
            city = self.rng.choice(CITIES)
            second = dict(first)
            second.update(
                merchant_clean=merchant,
                merchant_raw=raw_merchant(self.rng, merchant, city),
                city=city,
                amount=self.rng.randint(9500, 24000),
            )
            self.ledger.claims.append(second)
            self.taken.add(id(second))
            mark(second, "R4", second["amount"])

    def r5_split_purchases(self) -> None:
        for _ in range(self.count(5)):
            vendor = self.regular_vendor()
            day = self.ledger.free_day(vendor["vendor_id"])
            for _ in range(3):
                # three parts, each safely under the limit, together well over it
                cents = self.rng.randint(self.limit * 45 // 100, self.limit * 85 // 100)
                lines = self.ledger.invoice(day, vendor, cents)
                self.taken.add(id(lines))
                mark(lines[0], "R5", cents)

    def r6_just_below_limit(self) -> None:
        floor = round(self.limit * (1 - self.policy.just_below_pct))
        for _ in range(self.count(8)):
            vendor = self.regular_vendor()
            cents = self.rng.randint(floor + 100, self.limit - 100)
            lines = self.ledger.invoice(self.ledger.free_day(vendor["vendor_id"]), vendor, cents)
            self.taken.add(id(lines))
            mark(lines[0], "R6", cents)

    def r7_misclassified_claims(self) -> None:
        wrong = {"lodging": "6100", "airline": "6100", "car_rental": "6100", "meals": "6200"}
        for claim in self.take_claims(self.count(12), *wrong):
            claim["gl_account"] = wrong[claim["merchant_category"]]
            mark(claim, "R7", claim["amount"])

    def r8_prohibited_merchants(self) -> None:
        categories = [c for c in self.policy.prohibited_categories if c in PROHIBITED_MERCHANTS]
        for i in range(self.count(10)):
            category = categories[i % len(categories)]
            merchant = self.rng.choice(PROHIBITED_MERCHANTS[category])
            employee = self.rng.choice(self.company.employees)
            city = self.rng.choice(CITIES)
            cents = self.rng.randint(1200, 18000)
            claim = self.ledger.claim(
                employee,
                self.rng.choice(self.ledger.workdays),
                category,
                merchant,
                raw_merchant(self.rng, merchant, city),
                cents,
                MISC,
                city=city,
            )
            self.taken.add(id(claim))
            mark(claim, "R8", cents)

    def r9_off_hours_postings(self) -> None:
        start, end = self.policy.business_hours
        for i, lines in enumerate(self.take_invoices(self.count(10))):
            if i % 2:
                hour = self.rng.choice([h for h in range(24) if h < start or h >= end])
                changes = {"posting_time": time(hour, self.rng.randrange(60))}
            else:
                day = lines[0]["posting_date"]
                changes = {"posting_date": day + timedelta(days=(5 - day.weekday()) % 7)}
            for line in lines:
                line.update(changes)
            mark(lines[0], "R9", lines[0]["amount"])

    def r10_unmatched_reversals(self) -> None:
        for _ in range(self.count(6)):
            vendor = self.regular_vendor()
            cents = self.ledger.usual_cents(vendor)
            lines = self.ledger.invoice(self.rng.choice(self.ledger.workdays), vendor, -cents)
            self.taken.add(id(lines))
            mark(lines[0], "R10", cents)

    def r11_excess_mileage(self) -> None:
        cap = int(self.policy.mileage_daily_cap_km)
        for claim in self.take_claims(self.count(6), "mileage"):
            km = self.rng.randint(cap + 60, cap * 2)
            claim["mileage_km"] = float(km)
            claim["amount"] = km * MILEAGE_RATE_CENTS
            mark(claim, "R11", (km - cap) * MILEAGE_RATE_CENTS)

    def r12_ghost_vendors(self) -> None:
        ghosts = self.company.vendors[GHOST_VENDORS]
        owners = self.rng.sample(self.company.employees, len(ghosts))
        for i, (vendor, owner) in enumerate(zip(ghosts, owners, strict=True)):
            field = "bank_account_hash" if i % 2 == 0 else "address"
            vendor[field] = owner[field]
            for _ in range(max(2, round(4 * self.scale))):
                cents = self.rng.randint(80000, 400000)
                day = self.ledger.free_day(vendor["vendor_id"])
                lines = self.ledger.invoice(day, vendor, cents)
                self.taken.add(id(lines))
                mark(lines[0], "R12", cents)

    def r13_new_vendor_big_payment(self) -> None:
        vendors = self.company.vendors[NEW_VENDORS]
        for vendor in vendors[: min(self.count(4), len(vendors))]:
            day = self.rng.choice(self.ledger.workdays[30:])
            age = self.rng.randint(2, self.policy.new_vendor_days - 1)
            vendor["created_date"] = day - timedelta(days=age)
            cents = self.rng.randint(2_000_000, 6_000_000)
            lines = self.ledger.invoice(day, vendor, cents)
            self.taken.add(id(lines))
            mark(lines[0], "R13", cents)

    def r14_self_approval(self) -> None:
        for lines in self.take_invoices(self.count(8)):
            for line in lines:
                line["approved_by"] = line["created_by"]
            mark(lines[0], "R14", lines[0]["amount"])

    def r15_late_submission(self) -> None:
        for claim in self.take_claims(self.count(10), "meals", "rideshare", "office_supplies"):
            late = self.policy.late_submit_days + self.rng.randint(5, 120)
            claim["submit_date"] = claim["expense_date"] + timedelta(days=late)
            mark(claim, "R15", claim["amount"])

    def rules(self) -> None:
        self.r1_r2_duplicate_payments()
        self.r3_duplicate_claims()
        self.r4_two_hotels_same_night()
        self.r5_split_purchases()
        self.r6_just_below_limit()
        self.r7_misclassified_claims()
        self.r8_prohibited_merchants()
        self.r9_off_hours_postings()
        self.r10_unmatched_reversals()
        self.r11_excess_mileage()
        self.r12_ghost_vendors()
        self.r13_new_vendor_big_payment()
        self.r14_self_approval()
        self.r15_late_submission()
