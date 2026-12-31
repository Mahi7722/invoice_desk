"""The rules in force. Every number the process relies on lives here, in one place.

These are assumptions we chose for the case study. A real company would set its own.
"""

PRICE_TOLERANCE = 0.02        # A price, or an order total, may be up to 2% higher than agreed.
ROUNDING = 2.0                # Sums may differ by up to 2 rupees because of rounding.
AUTO_APPROVE_LIMIT = 500_000  # Above this total a person always signs, even if every check passes.
MAX_AGE_DAYS = 180            # Older invoices go to a person.
PO_MATCH_MIN = 0.75           # How sure we must be before suggesting an order.
PO_MATCH_LEAD = 0.15          # How far ahead of the second-best order the suggestion must be.
SAME_BILL_WINDOW_DAYS = 45    # Same vendor, order and amount inside this window looks like a repeat.

PLAIN_RULES = [
    {"name": "Price tolerance", "value": "2%",
     "why": "Small price changes are normal. Bigger ones need a person."},
    {"name": "Over the order total", "value": "2%",
     "why": "We add up every invoice on an order, so several small bills can't quietly go past it."},
    {"name": "Bank account", "value": "Must match our records",
     "why": "A changed account needs a phone call to the number we already have, never the one on the invoice."},
    {"name": "Repeat invoices", "value": "Rejected",
     "why": "Same vendor and amount, with a matching or similar number or the same service month."},
    {"name": "Credit notes", "value": "Never paid",
     "why": "They lower what we owe, so no answer can turn one into a payment."},
    {"name": "No order number", "value": "A person confirms",
     "why": "The app suggests the likely order and shows how sure it is. It never decides that alone."},
    {"name": "Automatic approval limit", "value": "₹5,00,000",
     "why": "Above this a person always signs, even when every check passes."},
    {"name": "Invoice age", "value": "Up to 180 days",
     "why": "Very old invoices are often repeats or already disputed."},
]
