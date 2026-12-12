from app.web import Model


class Invoice(Model):
    id: int = 0
    customer: str = ""
    amount: float = 0.0
    status: str = "draft"
    refunded: float = 0.0
