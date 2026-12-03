"""Anomalies no rule describes: only statistics or ML should find them."""

from app.data_gen.anomalies import BENFORD_VENDOR, Injector, mark

BENFORD_INVOICES = 110  # Benford tests need at least 100 transactions
BURST_SIZE = 15


def peer_extremes(inject: Injector) -> None:
    """An invoice many times larger than anything normal for that vendor."""
    for _ in range(inject.count(8)):
        vendor = inject.regular_vendor()
        cents = round(vendor["median_cents"] * inject.rng.uniform(9, 15))
        day = inject.ledger.free_day(vendor["vendor_id"])
        mark(inject.ledger.invoice(day, vendor, cents)[0], "STAT_PEER_EXTREME", cents)


def frequency_bursts(inject: Injector) -> None:
    """One small vendor suddenly bills many times in a day (total stays under the limit)."""
    for _ in range(max(1, round(2 * inject.scale))):
        vendor = inject.regular_vendor(max_median=50000)
        day = inject.ledger.free_day(vendor["vendor_id"])
        for _ in range(BURST_SIZE):
            cents = inject.rng.randint(4000, inject.limit // BURST_SIZE - 100)
            mark(inject.ledger.invoice(day, vendor, cents)[0], "STAT_FREQ_BURST", cents)


def round_amounts(inject: Injector) -> None:
    """Suspiciously round invoices from vendors that never bill round figures."""
    for _ in range(inject.count(10)):
        vendor = inject.regular_vendor()
        cents = inject.rng.choice([1000, 2000, 3000, 4000, 7000]) * 100
        day = inject.ledger.free_day(vendor["vendor_id"])
        mark(inject.ledger.invoice(day, vendor, cents)[0], "STAT_ROUND_AMOUNT", cents)


def non_benford_vendor(inject: Injector) -> None:
    """A vendor whose amounts nearly all start with 7, 8 or 9."""
    vendor = inject.company.vendors[BENFORD_VENDOR]
    for day in inject.rng.sample(inject.ledger.workdays, BENFORD_INVOICES):
        cents = inject.rng.randint(70000, 99999)
        mark(inject.ledger.invoice(day, vendor, cents)[0], "STAT_BENFORD", cents)


def statistical(inject: Injector) -> None:
    peer_extremes(inject)
    frequency_bursts(inject)
    round_amounts(inject)
    non_benford_vendor(inject)
