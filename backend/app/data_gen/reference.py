"""Master data: chart of accounts, org, employees, vendors and merchants."""

import hashlib
import random
from dataclasses import dataclass
from datetime import date, timedelta

from app.core.policy import Policy

ENTITY = "US01"
CURRENCY = "USD"
START = date(2025, 1, 1)
CASH, PAYABLES, SALARIES, MISC = "1000", "2000", "6000", "6990"

# department -> business unit
DEPARTMENTS = {
    "Sales": "Services",
    "Marketing": "Services",
    "Engineering": "Products",
    "Operations": "Products",
    "IT": "Products",
    "Finance": "Corporate",
    "HR": "Corporate",
    "Legal": "Corporate",
}
COST_CENTERS = {name: f"CC-{100 + 10 * i}" for i, name in enumerate(DEPARTMENTS)}

# Accounts the detectors care about: code -> (name, merchant categories that belong there).
# An account with no expected categories accepts anything.
EXPENSE_ACCOUNTS = {
    SALARIES: ("Salaries and Wages", []),
    "6100": ("Travel - General", ["rideshare", "parking", "fuel", "rail"]),
    "6110": ("Airfare", ["airline"]),
    "6120": ("Lodging", ["lodging"]),
    "6130": ("Car Rental", ["car_rental"]),
    "6140": ("Meals & Entertainment", ["meals", "catering"]),
    "6150": ("Mileage", ["mileage"]),
    "6200": ("Office Supplies", ["office_supplies"]),
    "6300": ("Software and Subscriptions", ["software"]),
    "6310": ("Computer Hardware", ["hardware"]),
    "6400": ("Telecom", ["telecom"]),
    "6410": ("Utilities", ["utilities"]),
    "6420": ("Rent", ["rent"]),
    "6430": ("Repairs and Maintenance", ["maintenance"]),
    "6500": ("Freight and Shipping", ["shipping"]),
    "6600": ("Advertising", ["advertising"]),
    "6700": ("Consulting Fees", ["consulting"]),
    "6710": ("Legal Fees", ["legal"]),
    "6720": ("Insurance", ["insurance"]),
    "6730": ("Training", ["training"]),
    "6740": ("Catering", ["catering"]),
    "6800": ("Bank Fees", ["bank_fees"]),
    MISC: ("Miscellaneous Expense", []),
}

# The rest of the chart, so uploads and the LLM layer see a realistic ledger.
OTHER_ACCOUNTS = {
    "asset": [
        "Cash", "Petty Cash", "Accounts Receivable", "Allowance for Doubtful Accounts",
        "Inventory", "Prepaid Expenses", "Prepaid Insurance", "Deposits", "Employee Advances",
        "Furniture", "Computer Equipment", "Leasehold Improvements", "Vehicles",
        "Accumulated Depreciation", "Intangible Assets",
    ],
    "liability": [
        "Accounts Payable", "Accrued Expenses", "Accrued Payroll", "Payroll Taxes Payable",
        "Sales Tax Payable", "Income Tax Payable", "Deferred Revenue", "Corporate Card Payable",
        "Short-term Loans", "Long-term Debt", "Lease Liability", "Customer Deposits",
    ],
    "equity": ["Common Stock", "Additional Paid-in Capital", "Retained Earnings", "Dividends"],
    "revenue": [
        "Product Revenue", "Service Revenue", "Subscription Revenue", "Support Revenue",
        "Discounts and Allowances", "Interest Income", "Other Income",
    ],
    "expense": [
        "Cost of Goods Sold", "Payroll Taxes", "Employee Benefits", "Recruiting",
        "Depreciation", "Amortization", "Interest Expense", "Bad Debt Expense",
        "Property Taxes", "Licenses and Permits", "Dues and Memberships", "Postage",
        "Printing", "Security Services", "Cleaning Services", "Research Materials",
        "Charitable Contributions", "Foreign Exchange Loss", "Income Tax Expense",
    ],
}  # fmt: skip
OTHER_ACCOUNT_BASE = {
    "asset": 1000,
    "liability": 2000,
    "equity": 3000,
    "revenue": 4000,
    "expense": 7000,
}

# vendor category -> (gl account, typical invoice in dollars)
VENDOR_CATEGORIES = {
    "office_supplies": ("6200", 220),
    "software": ("6300", 1100),
    "hardware": ("6310", 1600),
    "telecom": ("6400", 600),
    "utilities": ("6410", 900),
    "maintenance": ("6430", 700),
    "shipping": ("6500", 300),
    "advertising": ("6600", 2400),
    "consulting": ("6700", 3800),
    "legal": ("6710", 3000),
    "insurance": ("6720", 2000),
    "training": ("6730", 800),
    "catering": ("6740", 450),
    "rent": ("6420", 14000),
}

PROHIBITED_MERCHANTS = {
    "streaming": ["Netflix", "Spotify", "Hulu"],
    "fitness": ["Planet Fitness", "Equinox", "Peloton"],
    "liquor": ["Total Wine", "BevMo"],
    "gambling": ["DraftKings", "BetMGM"],
    "gaming": ["Steam Games", "PlayStation Store"],
    "sports_club": ["City Golf Club", "Lakeside Tennis Club"],
    "wellness": ["Zen Day Spa", "Massage Envy"],
}

# category -> merchant names used on expense claims
MERCHANTS = {
    "lodging": [
        "Marriott", "Hilton", "Hyatt", "Sheraton", "Westin", "Holiday Inn", "Hampton Inn",
        "Courtyard", "Fairfield Inn", "Radisson", "Best Western", "Embassy Suites",
        "Residence Inn", "Aloft", "La Quinta",
    ],
    "meals": [
        "Starbucks", "Blue Bottle", "Peets Coffee", "Dunkin", "Chipotle", "Sweetgreen",
        "Panera Bread", "Shake Shack", "Olive Garden", "Chilis", "Subway", "Five Guys",
        "Cheesecake Factory", "PF Changs", "Nandos", "Cava", "Pret A Manger", "Jersey Mikes",
        "Jimmy Johns", "Potbelly", "Qdoba", "Wingstop", "Dennys", "IHOP", "Outback Steakhouse",
        "Red Lobster", "Applebees", "Buffalo Wild Wings", "Noodles and Co", "Einstein Bagels",
        "Tim Hortons", "Corner Bakery", "True Food Kitchen", "Maggianos", "BJs Brewhouse",
        "Panda Express", "Taco Bell", "McDonalds", "Wendys", "Chick-fil-A", "In-N-Out",
        "Portillos", "Zaxbys", "Culvers", "Habit Burger", "Mod Pizza", "Dominos",
        "Pizza Hut", "Seamless", "DoorDash",
    ],
    "airline": [
        "Delta", "United", "American Airlines", "Southwest", "JetBlue", "Alaska Air",
        "Frontier", "Spirit", "Lufthansa", "British Airways",
    ],
    "car_rental": ["Hertz", "Avis", "Enterprise", "National", "Budget", "Sixt"],
    "rideshare": ["Uber", "Lyft", "Yellow Cab", "Curb"],
    "parking": [
        "SP Plus", "LAZ Parking", "ParkWhiz", "SpotHero", "ABM Parking", "Impark",
        "Ace Parking", "City Parking",
    ],
    "fuel": ["Shell", "Chevron", "ExxonMobil", "BP", "Marathon", "Sunoco", "Valero", "Costco Gas"],
    "office_supplies": [
        "Staples", "Office Depot", "Amazon Business", "Target", "Walmart", "Uline", "Quill",
        "FedEx Office",
    ],
    "software": [
        "GitHub", "Atlassian", "Zoom", "Slack", "Notion", "Figma", "Adobe", "Dropbox",
        "Canva", "Grammarly", "JetBrains", "Miro", "Loom", "Calendly", "Zapier",
    ],
    "training": ["Coursera", "Udemy", "Pluralsight", "OReilly", "LinkedIn Learning", "Skillsoft"],
}  # fmt: skip

CITIES = ["Austin", "Boston", "Chicago", "Denver", "New York", "Seattle", "Atlanta", "San Jose"]
STREETS = ["Maple", "Oak", "Cedar", "Pine", "Elm", "Birch", "Walnut", "Spruce", "Willow", "Aspen"]
FIRST_NAMES = [
    "Aarav", "Maria", "James", "Priya", "Chen", "Fatima", "Liam", "Sofia", "Noah", "Amara",
    "Diego", "Yuki", "Omar", "Elena", "Kofi", "Hannah", "Ravi", "Ingrid", "Mateo", "Zara",
]  # fmt: skip
LAST_NAMES = [
    "Sharma", "Garcia", "Walker", "Patel", "Wang", "Haddad", "Murphy", "Rossi", "Kim", "Okafor",
    "Lopez", "Tanaka", "Farouk", "Petrova", "Mensah", "Schmidt", "Iyer", "Larsen", "Silva", "Khan",
]  # fmt: skip
VENDOR_PREFIXES = [
    "Apex", "Bluewater", "Cascade", "Delta Ridge", "Evergreen", "Falcon", "Granite", "Harbor",
    "Ironwood", "Juniper", "Keystone", "Lumen", "Meridian", "Northgate", "Orchard", "Pinnacle",
    "Quantum", "Redwood", "Summit", "Tidewater",
]  # fmt: skip
VENDOR_SUFFIXES = ["LLC", "Inc", "Group", "Partners", "Co"]


@dataclass
class Company:
    rng: random.Random
    policy: Policy
    months: int
    coa: list[dict]
    employees: list[dict]
    vendors: list[dict]  # carry a private "category" and "median_cents"

    @property
    def end(self) -> date:
        year, month = divmod(self.months, 12)
        return date(START.year + year, month + 1, 1) - timedelta(days=1)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _address(rng: random.Random, number: int) -> str:
    # the running number keeps every address unique, so only injected vendors match employees
    return f"{number} {rng.choice(STREETS)} St, {rng.choice(CITIES)}"


def chart_of_accounts() -> list[dict]:
    rows = {
        code: {"gl_account": code, "name": name, "type": "expense", "expected_categories": cats}
        for code, (name, cats) in EXPENSE_ACCOUNTS.items()
    }
    for kind, names in OTHER_ACCOUNTS.items():
        for i, name in enumerate(names):
            code = str(OTHER_ACCOUNT_BASE[kind] + 10 * i)
            if name == "Accounts Payable":
                code = PAYABLES
            elif code == PAYABLES:
                code = "2005"
            rows[code] = {
                "gl_account": code,
                "name": name,
                "type": kind,
                "expected_categories": [],
            }
    return [rows[code] for code in sorted(rows)]


def employees(rng: random.Random, count: int) -> list[dict]:
    names = rng.sample([f"{f} {last}" for f in FIRST_NAMES for last in LAST_NAMES], count)
    departments = list(DEPARTMENTS)
    people = []
    for i, name in enumerate(names):
        # Finance gets a few extra people: they create and approve journals.
        department = "Finance" if i % 10 == 9 else departments[i % len(departments)]
        people.append(
            {
                "employee_id": f"EMP-{i + 1:04d}",
                "name": name,
                "department": department,
                "manager_id": None,
                "address": _address(rng, 100 + i),
                "bank_account_hash": _hash(f"employee-{i}"),
            }
        )
    heads = {}
    for person in people:
        heads.setdefault(person["department"], person["employee_id"])
    top = people[0]["employee_id"]
    for person in people[1:]:
        head = heads[person["department"]]
        person["manager_id"] = top if person["employee_id"] == head else head
    return people


def vendors(rng: random.Random, count: int = 200) -> list[dict]:
    names = rng.sample(
        [f"{p} {c} {s}" for p in VENDOR_PREFIXES for c in ("Supply", "Services", "Works")
         for s in VENDOR_SUFFIXES],
        count,
    )  # fmt: skip
    categories = list(VENDOR_CATEGORIES)
    rows = []
    for i, name in enumerate(names):
        category = categories[i % len(categories)]
        typical = VENDOR_CATEGORIES[category][1] * rng.uniform(0.6, 1.5)
        rows.append(
            {
                "vendor_id": f"VEN-{i + 1:04d}",
                "name": name,
                "address": _address(rng, 5000 + i),
                "bank_account_hash": _hash(f"vendor-{i}"),
                "tax_id": f"{rng.randint(10, 99)}-{rng.randint(1000000, 9999999)}",
                "created_date": date(2018, 1, 1) + timedelta(days=rng.randrange(2300)),
                "category": category,
                "median_cents": round(typical * 100),
            }
        )
    return rows


def raw_merchant(rng: random.Random, clean: str, city: str) -> str:
    """The same merchant as it shows up on a card feed."""
    name = clean.upper()
    return rng.choice(
        [
            name,
            f"SQ *{name} #{rng.randint(100, 999)}",
            f"PAYPAL *{name.replace(' ', '')}",
            f"TST* {name}",
            f"{name} {city.upper()[:3]} {rng.randint(1, 99):04d}",
            f"{name.replace(' ', '')}.COM",
        ]
    )


def build_company(seed: int, employee_count: int, months: int, policy: Policy) -> Company:
    rng = random.Random(seed)  # noqa: S311 (reproducible fake data, not cryptography)
    return Company(
        rng=rng,
        policy=policy,
        months=months,
        coa=chart_of_accounts(),
        employees=employees(rng, employee_count),
        vendors=vendors(rng),
    )
