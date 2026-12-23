"""The demo's web pages, so SpecGuard can check its screens on a running "preview build".

Run it from examples/acme_billing:

    python -m app.site --port 8000      # then open http://127.0.0.1:8000/pricing

Standard library only. Pages are drawn from app/templates/*.html with values from the billing code,
so a change to the code (a seat limit, a tax rate) shows up on screen.
"""
from __future__ import annotations

import argparse
import html
import os
import string
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.billing.pricing import price_invoice
from app.users.accounts import SEAT_LIMITS

TEMPLATES = os.path.join(os.path.dirname(__file__), "templates")
SAMPLE_INVOICE = {"id": 7, "customer": "Globex GmbH", "plan": "pro", "seats": 10, "unit_price": 100,
                  "country": "DE", "status": "Paid"}


def render(name: str, **values) -> str:
    with open(os.path.join(TEMPLATES, name), encoding="utf-8") as f:
        page = string.Template(f.read()).safe_substitute({k: html.escape(str(v)) for k, v in values.items()})
    with open(os.path.join(TEMPLATES, "layout.html"), encoding="utf-8") as f:
        return string.Template(f.read()).safe_substitute(title=html.escape(values.get("title", "Acme Billing")),
                                                         body=page)


def money(x: float) -> str:
    return f"${x:,.2f}"


def page_for(path: str):
    if path == "/":
        return 200, render("home.html", title="Acme Billing")
    if path == "/pricing":
        return 200, render("pricing.html", title="Pricing", starter_seats=SEAT_LIMITS["starter"],
                           pro_seats=SEAT_LIMITS["pro"])
    if path == f"/invoices/{SAMPLE_INVOICE['id']}":
        inv = SAMPLE_INVOICE
        total = price_invoice(inv["plan"], inv["seats"], inv["unit_price"], inv["country"])
        return 200, render("invoice.html", title=f"Invoice #{inv['id']}", id=inv["id"], customer=inv["customer"],
                           seats=inv["seats"], plan=inv["plan"].title(), total=money(total), status=inv["status"])
    return 404, render("not_found.html", title="Not found")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - http.server API
        status, body = page_for(self.path.split("?", 1)[0])
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # keep test output quiet
        pass


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the Acme Billing demo pages")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"Acme Billing demo on http://{a.host}:{srv.server_address[1]}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
