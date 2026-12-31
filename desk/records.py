"""The company's own records: approved vendors, purchase orders and invoices already paid.

They start as the demo records in data/. After that they can come from a connected Google Sheet,
an uploaded Excel file, or an order typed in by hand. Every invoice is checked against whatever is here now.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


COMPANY = _load("company.json")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def order_value(order):
    return sum(line["quantity"] * line["unit_price"] for line in order["lines"])


def order_quantity(order):
    """Total units ordered, only when the whole order is in one unit (12 trips, 6 months)."""
    units = {line["unit"] for line in order["lines"]}
    if len(units) != 1:
        return None, None
    return sum(line["quantity"] for line in order["lines"]), units.pop()


def billed_on(order_id, ledger):
    return [entry for entry in ledger if entry.get("po_id") == order_id]


KEEP_CHANGES = 6 * 60 * 60  # The demo is shared, so uploads and typed orders clear themselves after six hours. A connected sheet stays.


class Book:
    """One complete set of records, and where they came from."""

    def __init__(self, vendors, orders, paid, source=None, updated_at=None):
        self.vendors, self.orders, self.paid = vendors, orders, paid
        for o in orders:  # An order without a title is called after its first item.
            o["title"] = o.get("title") or (o["lines"][0]["item"] if o.get("lines") else f"Order {o['id']}")
        self.source = source or {"kind": "demo", "name": "Demo records"}
        self.updated_at = updated_at

    @classmethod
    def demo(cls):
        return cls(_load("vendors.json"), _load("purchase_orders.json"), _load("paid_invoices.json"))

    @classmethod
    def current(cls, history):
        saved = history.get_value("records")
        return cls(saved["vendors"], saved["orders"], saved["paid"], saved["source"], saved["updated_at"]) if saved else cls.demo()

    def save(self, history):
        self.updated_at = now()
        history.set_value("records", {"vendors": self.vendors, "orders": self.orders, "paid": self.paid, "source": self.source, "updated_at": self.updated_at},
                          None if self.source.get("kind") == "sheet" else KEEP_CHANGES)
        return self

    def vendor(self, vendor_id):
        return next((v for v in self.vendors if v["id"] == vendor_id), None)

    def order(self, order_id):
        return next((o for o in self.orders if o["id"] == order_id), None)
