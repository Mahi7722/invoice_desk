"""The company's own records: approved vendors, purchase orders and invoices already paid."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


COMPANY = _load("company.json")
VENDORS = _load("vendors.json")
ORDERS = _load("purchase_orders.json")
PAID = _load("paid_invoices.json")


def order_value(order):
    return sum(line["quantity"] * line["unit_price"] for line in order["lines"])


def order_quantity(order):
    """Total units ordered, only when the whole order is in one unit (12 trips, 6 months)."""
    units = {line["unit"] for line in order["lines"]}
    if len(units) != 1:
        return None, None
    return sum(line["quantity"] for line in order["lines"]), units.pop()


def vendor_by_id(vendor_id):
    return next((v for v in VENDORS if v["id"] == vendor_id), None)


def order_by_id(order_id):
    return next((o for o in ORDERS if o["id"] == order_id), None)


def billed_on(order_id, ledger):
    return [entry for entry in ledger if entry.get("po_id") == order_id]
