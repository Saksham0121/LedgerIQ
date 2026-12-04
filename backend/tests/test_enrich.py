import pytest

from app.services.enrich import normalize_merchant

CASES = [
    ("SQ *STARBUCKS #482", "Starbucks", "meals"),
    ("PAYPAL *HOLIDAYINN", "Holiday Inn", "lodging"),
    ("TST* SHAKE SHACK", "Shake Shack", "meals"),
    ("MARRIOTT AUS 0042", "Marriott", "lodging"),
    ("AMERICANAIRLINES.COM", "American Airlines", "airline"),
    ("UBER   ", "Uber", "rideshare"),
    ("uber *trip help.uber.com", "Uber", "rideshare"),
    ("Chick-fil-A #01234", "Chick-fil-A", "meals"),
    ("HERTZ RENT-A-CAR 0007", "Hertz", "car_rental"),
    ("STARBUKS", "Starbucks", "meals"),
    ("BP BOS 0091", "BP", "fuel"),
    ("NETFLIX.COM", "Netflix", "streaming"),
    ("SPOTHERO 2231", "SpotHero", "parking"),
    ("ACME WIDGETS LTD", "Acme Widgets Ltd", "unknown"),
    ("", None, "unknown"),
]


@pytest.mark.parametrize(("raw", "name", "category"), CASES)
def test_normalize_merchant(raw, name, category):
    assert normalize_merchant(raw) == (name, category)
