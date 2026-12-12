"""Pricing rules agreed with Finance."""

MAX_DISCOUNT = 0.30
ENTERPRISE_THRESHOLD = 10_000
EU_VAT = {"DE": 0.19, "FR": 0.20, "NL": 0.21}


def compute_discount(plan, seats, total):
    """Volume discount for annual plans."""
    discount = 0.0
    if plan == "enterprise" and total >= ENTERPRISE_THRESHOLD:
        discount = 0.15
    elif seats >= 50:
        discount = 0.10
    return min(discount, MAX_DISCOUNT)


def apply_tax(total, country):
    rate = EU_VAT.get(country, 0.0)
    return round(total * (1 + rate), 2)


def price_invoice(plan, seats, unit_price, country):
    subtotal = seats * unit_price
    discounted = subtotal * (1 - compute_discount(plan, seats, subtotal))
    return apply_tax(discounted, country)
