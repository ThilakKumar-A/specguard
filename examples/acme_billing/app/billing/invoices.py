from app.auth.permissions import require_role
from app.billing.models import Invoice
from app.billing.pricing import price_invoice
from app.web import HTTPError, Router

router = Router(prefix="/invoices")
DB = {}


@router.post("")
@require_role("owner", "billing_admin")
def create_invoice(user, customer, plan, seats, unit_price, country="US"):
    if seats <= 0:
        raise HTTPError(400, "seats must be positive")
    if unit_price < 0:
        raise HTTPError(400, "price cannot be negative")
    inv = Invoice(id=len(DB) + 1, customer=customer,
                  amount=price_invoice(plan, seats, unit_price, country))
    DB[inv.id] = inv
    return inv


@router.post("/{invoice_id}/pay")
@require_role("owner", "billing_admin")
def pay_invoice(user, invoice_id):
    inv = DB[int(invoice_id)]
    if inv.status != "draft":
        raise HTTPError(409, "only draft invoices can be paid")
    inv.status = "paid"
    return inv


@router.post("/{invoice_id}/refund")
@require_role("owner")
def refund_invoice(user, invoice_id, amount):
    inv = DB[int(invoice_id)]
    if inv.status != "paid":
        raise HTTPError(409, "only paid invoices can be refunded")
    if amount > inv.amount - inv.refunded:
        raise HTTPError(400, "refund exceeds remaining balance")
    inv.refunded += amount
    return inv
