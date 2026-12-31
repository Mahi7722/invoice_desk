"""What the warehouse counted. Finance can't pay for goods that didn't arrive.

A purchase order says what we asked for and an invoice says what the vendor wants to be paid for.
This is the third side: what really came off the truck, and how much of it was fit to use.
Only the Warehouse login can add a count. Finance can see it, but not change it.
"""
import json
import re
from datetime import date

from .records import DATA, KEEP_CHANGES
from .text import to_float

SERVICE_UNITS = {"trips", "months", "hours", "days", "weeks", "years", "visits", "jobs", "services", "sessions", "km"}
DEMO = json.loads((DATA / "receipts.json").read_text(encoding="utf-8"))


class CountProblem(Exception):
    """The count can't be saved. The message says why."""


def is_service(order):
    """Trucking and cleaning can't be counted. Imported orders may not say, so the unit gives it away."""
    if order.get("kind"):
        return order["kind"] == "service"
    return bool(order["lines"]) and all(line["unit"] in SERVICE_UNITS for line in order["lines"])


def receipts(history):
    """The demo counts, plus the ones typed in here. Those clear themselves after six hours, like other demo changes."""
    return DEMO + (history.get_value("receipts") or [])


def counted(order, all_receipts):
    """What has arrived so far for each item on an order, over all its deliveries."""
    mine = [r for r in all_receipts if r["po_id"] == order["id"]]
    items = {line["item"]: {"arrived": 0, "damaged": 0} for line in order["lines"]}
    for r in mine:
        for line in r["lines"]:
            if line["item"] in items:
                items[line["item"]]["arrived"] += line["arrived"]
                items[line["item"]]["damaged"] += line["damaged"]
    for one in items.values():
        one["good"] = max(0, one["arrived"] - one["damaged"])
    return items, mine


def received(order, all_receipts):
    """How much of an order is here in good condition, for the Received column. The warehouse's counts fill it in, so nobody types it.
    Items are weighed by their value, so 60 cheap labels don't count as much as 60 machines. Services have nothing to receive."""
    if is_service(order):
        return None
    items, mine = counted(order, all_receipts)
    lines = [{"item": line["item"], "unit": line["unit"], "ordered": line["quantity"], **items[line["item"]]} for line in order["lines"]]
    weight = [(line["quantity"] or 0) * (line.get("unit_price") or 0) for line in order["lines"]]
    if not sum(weight):
        weight = [1] * len(lines)
    share = sum(w * min(1, x["good"] / x["ordered"]) for w, x in zip(weight, lines) if x["ordered"]) / sum(weight)
    percent = 100 if share >= 1 else min(99, max(1, round(share * 100))) if share > 0 else 0  # 100% only when every piece is here.
    return {"percent": percent, "counted": bool(mine), "lines": lines}


def _whole(value, what, item):
    n = to_float(value)
    if n is None or n < 0:
        raise CountProblem(f"{item}: type how many {what}. Use 0 if there were none.")
    if n > 10_000_000:
        raise CountProblem(f"{item}: that number is too big.")
    return int(n) if n == int(n) else round(n, 3)


def record(form, order, who, history):
    """Save one count. Returns the new receipt."""
    if not order or order["status"] != "open" or is_service(order):
        raise CountProblem("This order isn't waiting for a delivery.")
    typed = {str(line.get("item")): line for line in form.get("lines") or [] if isinstance(line, dict)}
    lines = []
    for line in order["lines"]:
        sent = typed.get(line["item"]) or {}
        arrived = _whole(sent.get("arrived"), "arrived", line["item"])
        damaged = _whole(sent.get("damaged") or 0, "were damaged", line["item"])
        if damaged > arrived:
            raise CountProblem(f"{line['item']}: more are damaged than arrived. Check the two numbers.")
        lines.append({"item": line["item"], "arrived": arrived, "damaged": damaged})
    if not any(line["arrived"] for line in lines):
        raise CountProblem("Nothing arrived? Then there's nothing to save yet.")
    typed_before = history.get_value("receipts") or []
    last = max(int(re.sub(r"\D", "", r["id"]) or 0) for r in DEMO + typed_before)
    receipt = {"id": f"GRN-{last + 1}", "po_id": order["id"], "date": date.today().isoformat(), "by": who, "lines": lines,
               "note": re.sub(r"\s+", " ", str(form.get("note") or "")).strip()[:200] or None}
    history.set_value("receipts", typed_before + [receipt], KEEP_CHANGES)
    return receipt


def board(book, all_receipts, summaries):
    """What the Warehouse page shows. No prices and no billed amounts, so the count stays honest."""
    names = {v["id"]: v["name"] for v in book.vendors}
    waiting = {s.get("order") for s in summaries if s["status"] == "review" and s["issue"] in ("not_received", "short_delivery")}
    expected, done = [], []
    for order in book.orders:
        if is_service(order) or order["status"] != "open":
            continue
        items, mine = counted(order, all_receipts)
        lines = [{"item": line["item"], "unit": line["unit"], "ordered": line["quantity"], **items[line["item"]], "left": max(0, line["quantity"] - items[line["item"]]["good"])} for line in order["lines"]]
        if any(line["left"] for line in lines):
            expected.append({"id": order["id"], "title": order["title"], "vendor": names.get(order["vendor_id"], "Unknown vendor"), "raised": order["raised"], "lines": lines,
                             "started": bool(mine), "invoice_waiting": order["id"] in waiting})
    units = {(o["id"], line["item"]): (line["unit"], line["quantity"]) for o in book.orders for line in o["lines"]}
    vendors = {o["id"]: names.get(o["vendor_id"], "Unknown vendor") for o in book.orders}
    for r in sorted(all_receipts, key=lambda r: (r["date"], r["id"]), reverse=True):
        lines = [{**line, "unit": units.get((r["po_id"], line["item"]), ("", None))[0], "ordered": units.get((r["po_id"], line["item"]), ("", None))[1]} for line in r["lines"]]
        done.append({**r, "vendor": vendors.get(r["po_id"], "Order no longer in the records"), "lines": lines})
    return {"expected": sorted(expected, key=lambda o: (not o["invoice_waiting"], o["started"], o["id"])), "done": done[:30]}
