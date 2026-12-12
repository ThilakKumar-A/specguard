from app.billing.pricing import apply_tax, compute_discount, price_invoice


def test_enterprise_discount():
    assert compute_discount("enterprise", 10, 20_000) == 0.15


def test_volume_discount():
    assert compute_discount("pro", 60, 1_000) == 0.10


def test_no_discount_small_team():
    assert compute_discount("pro", 5, 500) == 0.0


def test_vat():
    assert apply_tax(100, "DE") == 119.0
    assert apply_tax(100, "US") == 100.0


def test_price_invoice():
    assert price_invoice("pro", 10, 10, "US") == 100.0
