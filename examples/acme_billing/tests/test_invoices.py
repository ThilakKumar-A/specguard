from app.billing import invoices
from app.web import Client

ADMIN = {"role": "billing_admin", "org": "acme"}
OWNER = {"role": "owner", "org": "acme"}
MEMBER = {"role": "member", "org": "acme"}


def test_create_invoice():
    code, inv = Client(ADMIN).call("POST", "/invoices", customer="c", plan="pro", seats=2, unit_price=50)
    assert code == 200 and inv.amount == 100.0


def test_member_cannot_create_invoice():
    code, _ = Client(MEMBER).call("POST", "/invoices", customer="c", plan="pro", seats=2, unit_price=50)
    assert code == 403


def test_rejects_zero_seats():
    code, _ = Client(ADMIN).call("POST", "/invoices", customer="c", plan="pro", seats=0, unit_price=50)
    assert code == 400


def test_refund_only_owner_and_paid():
    _, inv = Client(OWNER).call("POST", "/invoices", customer="c", plan="pro", seats=1, unit_price=100)
    assert Client(OWNER).call("POST", f"/invoices/{inv.id}/refund", amount=10)[0] == 409
    Client(OWNER).call("POST", f"/invoices/{inv.id}/pay")
    assert Client(ADMIN).call("POST", f"/invoices/{inv.id}/refund", amount=10)[0] == 403
    assert Client(OWNER).call("POST", f"/invoices/{inv.id}/refund", amount=1000)[0] == 400
    assert Client(OWNER).call("POST", f"/invoices/{inv.id}/refund", amount=10)[0] == 200
