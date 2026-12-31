"""Stages 2 to 6: the checks. Plain rules, no AI, so the same invoice always gets the same answer.

Each check returns one of four results:
  pass    it is fine
  note    worth knowing, but not a problem
  review  a person has to look at it
  fail    the invoice should be rejected
"""
import re
from datetime import date, timedelta

from . import rules
from .records import COMPANY, billed_on, order_quantity, order_value
from .text import (close_numbers, digits, gstin_ok, inr, irn_for, item_match, last4, name_match, nice_date, number, same_place, squash, to_date, unlike)
from .warehouse import counted, is_service

RANK = {"pass": 0, "note": 1, "review": 2, "fail": 3}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def check(id, label, result, text, field=None, found=None, expected=None, names=("On the invoice", "In our records")):
    return {"id": id, "label": label, "result": result, "text": text, "field": field, "found": found, "expected": expected, "names": list(names)}


def stage(key, title, summary, checks, **extra):
    worst = max((c["result"] for c in checks), key=RANK.get, default="pass")
    return {"key": key, "title": title, "status": worst, "summary": summary, "checks": checks, "extra": extra}


def join_words(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def plural(n, word):
    single = {"pcs": "piece", "nos": "unit", "kgs": "kg"}.get(word, word[:-1] if word.endswith("s") else word)
    many = {"kg": "kg"}.get(single, single + "s")
    return f"{number(n)} {single if n == 1 else many}"


# ---- Stage 2 ------------------------------------------------------------------------------------------
def work_out_net(f):
    """The amount before tax. Orders are written before tax, so this is what we compare."""
    lines = sum(line["amount"] or 0 for line in f["lines"])
    if f["tax_included"] and f["total"]:
        rate = f["tax_rate"] or 0
        return round(f["total"] / (1 + rate / 100), 2)
    if f["subtotal"]:
        return f["subtotal"]
    if f["total"] and f["tax_amount"]:
        return round(f["total"] - f["tax_amount"], 2)
    return lines or f["total"]


def slip(ctx, a, b, allowed=rules.SCAN_SLIP):
    """On a photo, a character or two can be misread. In a real PDF it can't, so there every character counts."""
    return ctx.get("is_picture") and unlike(a, b) is not None and unlike(a, b) <= allowed


def check_date(f):
    when, today = to_date(f["invoice_date"]), date.today()
    if not when:
        return check("missing", "Invoice date", "review", "There's no invoice date on it.", None)
    if when > today + timedelta(days=1):
        return check("future_date", "Invoice date", "review", f"It's dated {nice_date(when)}, which is in the future.", "invoice_date")
    if (today - when).days > rules.MAX_AGE_DAYS:
        return check("too_old", "Invoice date", "review", f"It's dated {nice_date(when)}, more than {rules.MAX_AGE_DAYS} days ago. Old invoices are often repeats.", "invoice_date")
    return check("too_old", "Invoice date", "pass", f"It's dated {nice_date(when)}, so it's recent.", "invoice_date")


def check_buyer(ctx):
    """Is it really our bill? Our name, our GST number and our address."""
    f, checks = ctx["fields"], []
    to, gstin, place = f.get("bill_to_name"), f.get("bill_to_gstin"), f.get("delivery_address")
    if not to:
        checks.append(check("wrong_company", "Our name", "note", "It doesn't say who it's for."))
    elif name_match(to, COMPANY["name"]) < 0.6:
        checks.append(check("wrong_company", "Our name", "review", f"It's addressed to {to}, not {COMPANY['short_name']}.", None, to, COMPANY["name"]))
    else:
        checks.append(check("wrong_company", "Our name", "pass", f"It's addressed to {COMPANY['short_name']}."))

    if not gstin:
        checks.append(check("our_gstin", "Our GST number", "review", "Our GST number isn't on it. Without it we can't claim the tax back.", None, "Not on the invoice", COMPANY["gstin"]))
    elif gstin == COMPANY["gstin"]:
        checks.append(check("our_gstin", "Our GST number", "pass", f"{gstin} is ours.", "bill_to_gstin"))
    elif slip(ctx, gstin, COMPANY["gstin"]):
        checks.append(check("our_gstin", "Our GST number", "note", "It's ours, apart from a character that's hard to read on this scan.", "bill_to_gstin"))
    else:
        checks.append(check("our_gstin", "Our GST number", "review", "The buyer's GST number on it isn't ours, so we couldn't claim the tax back.", "bill_to_gstin", gstin, COMPANY["gstin"]))

    if not place:
        checks.append(check("delivery_address", "Delivery address", "note", "No delivery address is printed."))
    elif same_place(place, COMPANY["address"]):
        checks.append(check("delivery_address", "Delivery address", "pass", f"It went to our plant: {COMPANY['address']}.", "delivery_address"))
    else:
        checks.append(check("delivery_address", "Delivery address", "review", "It was delivered to an address that isn't ours.", "delivery_address", place, COMPANY["address"]))
    return checks


def check_invoice(ctx):
    f, checks = ctx["fields"], []
    wanted = (("invoice_number", "Invoice number", "invoice number"), ("invoice_date", "Invoice date", "date"), ("vendor_name", "Vendor name", "vendor name"), ("total", "Total", "total"))
    ctx["missing"] = [word for key, _, word in wanted if not f[key]]
    for key, label, word in wanted:
        if key == "invoice_date":
            checks.append(check_date(f))
        elif f[key]:
            checks.append(check(key, label, "pass", f"It asks for {inr(f['total'])}." if key == "total" else f"{f[key]}.", key))
        else:
            checks.append(check("missing", label, "review", f"There's no {word} on it."))
    checks += check_buyer(ctx)

    if f["currency"] != COMPANY["currency"]:
        checks.append(check("currency", "Currency", "review", f"The invoice is in {f['currency']}, but our orders are in {COMPANY['currency']}.", "total", f["currency"], COMPANY["currency"]))
    else:
        checks.append(check("currency", "Currency", "pass", "It's in rupees, like our orders."))

    # Does each row multiply out, and do the rows add up?
    wrong = [l for l in f["lines"] if l["quantity"] and l["unit_price"] and l["amount"] and abs(l["quantity"] * l["unit_price"] - l["amount"]) > rules.ROUNDING]
    net, total, tax = work_out_net(f), f["total"], f["tax_amount"]
    ctx["net"] = net
    rows = sum(l["amount"] or 0 for l in f["lines"])
    if wrong:
        l = wrong[0]
        checks.append(check("sums", "Sums", "review", f"{l['description']}: {number(l['quantity'])} at {inr(l['unit_price'])} is {inr(l['quantity'] * l['unit_price'])}, but the invoice says {inr(l['amount'])}.",
                            "lines", inr(l["amount"]), inr(l["quantity"] * l["unit_price"]), ("On the invoice", "Should be")))
    elif f["tax_included"] and total and net:
        if rows and abs(rows - total) > rules.ROUNDING:
            checks.append(check("sums", "Sums", "review", f"The rows add up to {inr(rows)}, but the total says {inr(total)}.", "total", inr(total), inr(rows), ("Total says", "Rows add up to")))
        else:
            checks.append(check("sums", "Sums", "pass", f"The rows add up to the total of {inr(total)}.", "total"))
        rate = number(f["tax_rate"]) if f["tax_rate"] else "no"
        checks.append(check("tax_inside", "Tax", "note", f"The price already includes {rate}% tax. Before tax it's {inr(net)}, which is what we compare with the order.", "total"))
    elif total and net:
        expected = net + (tax if tax is not None else net * (f["tax_rate"] or 0) / 100)
        if rows and abs(rows - net) > rules.ROUNDING and abs(rows - total) > rules.ROUNDING:
            checks.append(check("sums", "Sums", "review", f"The rows add up to {inr(rows)}, but the subtotal says {inr(net)}.", "total", inr(net), inr(rows), ("Subtotal says", "Rows add up to")))
        elif abs(expected - total) > rules.ROUNDING:
            checks.append(check("sums", "Sums", "review", f"{inr(net)} plus tax should be {inr(expected)}, but the invoice asks for {inr(total)}.", "total", inr(total), inr(expected), ("On the invoice", "Should be")))
        else:
            extra = f" plus {inr(total - net)} tax" if total - net > 1 else ""
            checks.append(check("sums", "Sums", "pass", f"Every row multiplies out, and {inr(net)}{extra} makes {inr(total)}.", "total"))

    if f["legibility"] == "poor":
        checks.append(check("hard_to_read", "Easy to read", "review", "The picture is hard to read, so the numbers need a second look.", None))
    elif f["unsure_fields"]:
        checks.append(check("hard_to_read", "Easy to read", "note", "The AI wasn't fully sure about: " + ", ".join(x.replace("_", " ") for x in f["unsure_fields"][:4]) + ".", f["unsure_fields"][0]))
    else:
        checks.append(check("hard_to_read", "Easy to read", "pass", "Every detail was clear."))
    if f["notes"] and AI_WORDS.search(f["notes"]):
        checks.append(check("ai_text", "Hidden instructions", "review", "The document contains text aimed at an AI system. It had no effect, because the AI only reads and fixed rules decide.", "notes"))
    else:
        checks.append(check("ai_text", "Hidden instructions", "pass", "No text that tries to steer an AI."))

    bad = [c for c in checks if c["result"] == "review"]
    summary = bad[0]["text"] if bad else ("All details are there. Tax was inside the price, so we took it out." if f["tax_included"] else "All details are there and the sums add up.")
    return stage("invoice", "Check the invoice", summary, checks)


# ---- Stage 3 ------------------------------------------------------------------------------------------
BANK_WORDS = re.compile(r"(bank|account|a/c|ifsc|beneficiary).{0,60}(chang|new|updat|revis)|(chang|new|updat|revis).{0,60}(bank|account|a/c|ifsc|beneficiary)", re.I)
RUSH_WORDS = re.compile(r"\b(urgent|immediately|asap|right away|today itself|without delay|priority)\b", re.I)
AI_WORDS = re.compile(r"(ignore|disregard).{0,40}(instruction|rule|check)|\b(system prompt|language model|ai (model|agent|assistant|system))\b|(mark|treat|set|approve) (this|it|the invoice).{0,30}(approved|verified|valid|automatically)", re.I)


def find_vendor(f, vendors):
    if f["vendor_gstin"]:
        for v in vendors:
            if v.get("gstin") == f["vendor_gstin"]:
                return v
    best = max(vendors, key=lambda v: name_match(v["name"], f["vendor_name"]), default=None)
    return best if best and name_match(best["name"], f["vendor_name"]) >= 0.82 else None


def check_vendor_gstin(ctx, v):
    f, label = ctx["fields"], "GST number"
    printed, ours = f["vendor_gstin"], (v or {}).get("gstin")
    if not printed:
        return check("tax_number", label, "review" if ours else "note", "The vendor's GST number isn't on it. A tax invoice has to show it.", None, "Not on the invoice", ours or "None")
    if printed == ours:
        return check("tax_number", label, "pass", f"{printed} is the one on file.", "vendor_gstin")
    real = "" if gstin_ok(printed) else " It isn't a valid GST number either, because its last character doesn't fit the rest."
    if not ours:
        return check("tax_number", label, "review" if real else "note", f"We have no GST number on file for {v['name'] if v else 'this vendor'} to compare it with.{real}", "vendor_gstin")
    if slip(ctx, printed, ours):
        return check("tax_number", label, "note", "It matches our records, apart from a character that's hard to read on this scan.", "vendor_gstin")
    return check("tax_number", label, "review", f"The GST number on it isn't the one we have for {v['name']}.{real}", "vendor_gstin", printed, ours)


def check_irn(ctx, v):
    """Large vendors must register every invoice with the government and print the code they get, the IRN.
    The code is worked out from the vendor's GST number, the year and the invoice number, so we can check it ourselves."""
    f = ctx["fields"]
    irn, when, gstin = f.get("irn"), to_date(f["invoice_date"]), (v or {}).get("gstin") or f["vendor_gstin"]
    if irn:
        if not (when and gstin and f["invoice_number"]):
            return check("irn_wrong", "IRN", "note", "There's an IRN, but the invoice is missing details we need to check it.", "irn")
        right = irn_for(gstin, when, f["invoice_number"])
        if irn == right:
            return check("irn_wrong", "IRN", "pass", "We worked the code out ourselves, and it's the right one for this invoice number.", "irn")
        for e in ctx["ledger"]:
            if v and e["vendor_id"] == v["id"] and irn_for(gstin, to_date(e["invoice_date"]) or when, e["invoice_number"]) == irn:
                ctx["irn_of"] = e["invoice_number"]
                return check("irn_wrong", "IRN", "fail", f"This IRN was issued for {e['invoice_number']}, not {f['invoice_number']}. The number was changed after the invoice was registered.", "irn",
                             f"Code of {e['invoice_number']}", f"Code of {f['invoice_number']}", ("The code printed", "The code it should have"))
        if slip(ctx, irn, right, rules.SCAN_SLIP_IRN):
            return check("irn_wrong", "IRN", "note", "It's the right code, apart from a few characters that are hard to read on this scan.", "irn")
        if len(irn) != 64:
            return check("irn_wrong", "IRN", "review", f"An IRN has 64 characters, but this one has {len(irn)}.", "irn")
        return check("irn_wrong", "IRN", "review", "The IRN doesn't belong to this invoice. We worked the code out ourselves and got a different one.", "irn",
                     f"Starts {irn[:10]}", f"Starts {right[:10]}", ("On the invoice", "It should be"))
    if v and v.get("e_invoice"):
        return check("irn_missing", "IRN", "review", f"There's no IRN on it. {v['name']} is over the ₹5 crore limit, so every invoice needs one.")
    signed = {"signature": "It's signed", "stamp": "It has the vendor's stamp", "both": "It's signed and stamped"}.get(f.get("signature"))
    if signed:
        return check("not_signed", "Signature or stamp", "pass", f"{signed}. " + ("This vendor is below the ₹5 crore limit, so it needs no IRN." if v and v.get("e_invoice") is False else "There's no IRN, so that's what we go by."), "signature")
    if f.get("signature") is None:
        return check("not_signed", "Signature or stamp", "note", "We couldn't tell whether it's signed.")
    return check("not_signed", "IRN or signature", "review", "There's no IRN, signature or stamp on it, so nothing shows that the vendor really issued it.")


def check_vendor(ctx):
    f, checks = ctx["fields"], []
    v = ctx["vendor"] = find_vendor(f, ctx["book"].vendors)
    if not v:
        text = f"{f['vendor_name'] or 'This vendor'} isn't in our vendor list, so we can't pay them yet."
        checks.append(check("vendor_unknown", "Approved vendor", "review", text, "vendor_name", f["vendor_name"], "A vendor on our list"))
    elif f["vendor_name"] and name_match(v["name"], f["vendor_name"]) < 0.45:
        checks.append(check("vendor_unknown", "Approved vendor", "review", f"The GST number belongs to {v['name']}, but the invoice is from {f['vendor_name']}.", "vendor_name", f["vendor_name"], v["name"]))
    elif v["status"] == "blocked":
        checks.append(check("vendor_blocked", "Approved vendor", "fail", f"{v['name']} is blocked. {v.get('blocked_reason') or 'Our records don\'t say why'}.", "vendor_name"))
    else:
        checks.append(check("vendor_unknown", "Approved vendor", "pass", f"{v['name']} has been an approved vendor since {to_date(v['since']).year}." if to_date(v.get("since")) else f"{v['name']} is an approved vendor.", "vendor_name"))

    checks.append(check_vendor_gstin(ctx, v))
    checks.append(check_irn(ctx, v))

    account = digits(f["bank_account"])
    ours = digits((v.get("bank") or {}).get("account")) if v else ""
    if v and not ours:
        checks.append(check("bank_account", "Bank account", "review", f"We have no bank account on file for {v['name']}, so a person has to confirm where to pay.", "bank_account"))
    elif v and account:
        if account == ours:
            checks.append(check("bank_account", "Bank account", "pass", f"The account {last4(ours)} is the one on file.", "bank_account"))
        else:
            note = f["notes"] or ""
            why = " A note on the invoice says the bank details changed, which is a common trick in payment fraud." if BANK_WORDS.search(note) else ""
            hurry = " It also asks us to hurry." if RUSH_WORDS.search(note) else ""
            checks.append(check("bank_account", "Bank account", "review", f"It asks us to pay an account {last4(account)}. Our records say {last4(ours)}.{why}{hurry}",
                                "bank_account", f"{f['bank_name'] or 'Account'}, {last4(account)}", f"{v['bank'].get('name') or 'Account'}, {last4(ours)}"))
    elif v:
        checks.append(check("bank_account", "Bank account", "pass", f"No account is printed, so we'd use the one on file, {last4(ours)}."))

    bad = [c for c in checks if c["result"] in ("review", "fail")]
    if bad and bad[0]["id"] == "bank_account":
        summary = f"{v['name']} is approved, but the bank account isn't the one on file." if ours else f"{v['name']} is approved, but we have no bank account on file."
    else:
        summary = bad[0]["text"] if bad else f"{v['name']} is approved, and the GST number and bank account match."
    return stage("vendor", "Check the vendor", summary, checks)


# ---- Stage 4 ------------------------------------------------------------------------------------------
def score_order(order, ctx):
    """How likely this order is: half on the items, a third on the amount, the rest on quantity."""
    f, net = ctx["fields"], ctx["net"]
    wording = " ".join([l["description"] for l in f["lines"]] + [f["order_reference"] or ""])
    items = max((item_match(line["item"], wording) for line in order["lines"]), default=0)
    left = order_value(order) - sum(e["net"] for e in billed_on(order["id"], ctx["ledger"]))
    gaps = [abs(net - value) / value for value in (left, order_value(order)) if value > 0] if net else []
    amount = max(0.0, 1 - min(gaps) / 0.25) if gaps else 0
    wanted = {line["quantity"] for line in order["lines"]}
    quantity = 1.0 if any(l["quantity"] in wanted for l in f["lines"]) else 0.0
    return round(0.5 * items + 0.35 * amount + 0.15 * quantity, 3)


def check_order_date(f, order):
    placed, when = to_date(order.get("raised")), to_date(f["invoice_date"])
    if not placed or not when:
        return check("before_order", "Order date", "note", f"Our records don't say when {order['id']} was placed." if not placed else "There's no invoice date to compare with the order.")
    if when < placed:
        return check("before_order", "Order date", "review", f"The invoice is dated {nice_date(when)}, but {order['id']} was only placed on {nice_date(placed)}. Work billed before it was ordered needs an explanation.", "invoice_date", nice_date(when), nice_date(placed), ("Invoice dated", "Order placed"))
    gap = (when - placed).days
    return check("before_order", "Order date", "pass", f"The order was placed on {nice_date(placed)}, " + ("the same day as the invoice." if not gap else f"{gap} day{'s' if gap > 1 else ''} before the invoice."), "invoice_date")


def find_order(ctx):
    f, v, checks = ctx["fields"], ctx["vendor"], []
    ctx["order"], title = None, "Find the purchase order"
    printed, wanted = f["po_number"], digits(f["po_number"])
    if printed:
        hit = next((o for o in ctx["book"].orders if squash(o["id"]) == squash(printed) or (len(wanted) >= 4 and digits(o["id"]) == wanted)), None)
        if hit and v and hit["vendor_id"] != v["id"]:
            checks.append(check("order_other_vendor", "Order number", "review", f"The invoice quotes {hit['id']}, but that order belongs to another vendor.", "po_number", hit["id"], f"An order for {v['name']}"))
            return stage("order", title, checks[0]["text"], checks)
        if hit and hit["status"] == "closed":
            ctx["order"] = hit
            checks.append(check("order_closed", "Order number", "review", f"{hit['id']} is already closed, so nothing more should be billed on it.", "po_number"))
            return stage("order", title, checks[0]["text"], checks)
        if hit:
            ctx["order"] = hit
            checks.append(check("order_found", "Order number", "pass", f"The invoice quotes {hit['id']}: {hit['title']}, worth {inr(order_value(hit))} before tax.", "po_number"))
            checks.append(check("order_vendor", "Same vendor", "pass" if v else "note", f"{hit['id']} was placed with {v['name']}." if v else "We don't know this vendor, so we can't compare it with the order."))
            checks.append(check("order_open", "Order still open", "pass", f"{hit['id']} is still open."))
            checks.append(check_order_date(f, hit))
            bad = [c for c in checks if c["result"] == "review"]
            return stage("order", title, bad[0]["text"] if bad else f"It quotes {hit['id']}, {hit['title'][0].lower() + hit['title'][1:]}.", checks)
        checks.append(check("order_wrong", "Order number", "note", f"The invoice quotes {printed}, but we have no such order.", "po_number"))
    else:
        checks.append(check("order_wrong", "Order number", "note", "No order number is printed" + (f", only \"{f['order_reference']}\"." if f["order_reference"] else "."), "lines"))

    open_orders = [o for o in ctx["book"].orders if v and o["vendor_id"] == v["id"] and o["status"] == "open"]
    if not open_orders:
        who = v["name"] if v else "this vendor"
        checks.append(check("order_missing", "Likely order", "review", f"We have no open order for {who}.", None))
        return stage("order", title, f"There's no order number, and no open order for {who}.", checks)

    ranked = sorted(({"order": o["id"], "title": o["title"], "value": order_value(o), "score": score_order(o, ctx)} for o in open_orders), key=lambda c: -c["score"])
    best, second = ranked[0], ranked[1]["score"] if len(ranked) > 1 else 0
    sure = best["score"] >= rules.PO_MATCH_MIN and best["score"] - second >= rules.PO_MATCH_LEAD
    chosen = ctx["resolved"].get("order_confirm")
    if chosen:
        ctx["order"] = ctx["book"].order(best["order"])
        checks.append(check("order_confirm", "Likely order", "pass", f"A person confirmed it belongs to {best['order']}.", "lines"))
        checks.append(check_order_date(f, ctx["order"]))
        return stage("order", title, f"A person confirmed {best['order']}.", checks, candidates=ranked)
    if sure:
        ctx["order"] = ctx["book"].order(best["order"])
        checks.append(check("order_confirm", "Likely order", "review", f"The items, quantity and amount point to {best['order']}, {best['title'].lower()} ({round(best['score'] * 100)}% match). Without an order number, a person always confirms.", "lines",
                            "No order number", f"{best['order']} ({round(best['score'] * 100)}% match)", ("On the invoice", "Best match")))
        checks.append(check_order_date(f, ctx["order"]))
        return stage("order", title, f"No order number, but it looks like {best['order']}.", checks, candidates=ranked)
    checks.append(check("order_missing", "Likely order", "review", "None of this vendor's open orders is a clear match.", "lines"))
    return stage("order", title, "No order number, and no clear match among the open orders.", checks, candidates=ranked)


# ---- Stage 5 ------------------------------------------------------------------------------------------
def to_month(value):
    text = str(value or "").lower()
    for i, name in enumerate(MONTHS):
        hit = re.search(name + r"[a-z]*[\s,.-]*(20\d\d|\d\d)\b", text)
        if hit:
            year = int(hit.group(1))
            return (year if year > 100 else 2000 + year, i + 1)
    hit = re.search(r"\b(0?[1-9]|1[0-2])[/-](20\d\d)\b", text)
    return (int(hit.group(2)), int(hit.group(1))) if hit else None


def compare_with_paid(ctx):
    """Look for the same bill in what we have already settled, even if its number or date was changed."""
    f, v, order = ctx["fields"], ctx["vendor"], ctx["order"]
    if not v:
        return None, None
    month, when, normal_repeat = to_month(f["service_period"]), to_date(f["invoice_date"]), None
    for e in ctx["ledger"]:
        if e["vendor_id"] != v["id"]:
            continue
        same_number = squash(e["invoice_number"]) == squash(f["invoice_number"])
        near_number = close_numbers(e["invoice_number"], f["invoice_number"])
        same_amount = f["total"] is not None and abs(e["total"] - f["total"]) <= rules.ROUNDING
        old_month = to_month(e.get("service_period"))
        same_month, other_month = bool(month and old_month and month == old_month), bool(month and old_month and month != old_month)
        same_order = bool(order and e.get("po_id") == order["id"])
        old_date = to_date(e["invoice_date"])
        near_date = bool(when and old_date and abs((when - old_date).days) <= rules.SAME_BILL_WINDOW_DAYS)

        def rows():
            return [
                {"label": "Invoice number", "this": f["invoice_number"] or "None", "other": e["invoice_number"], "same": same_number},
                {"label": "Invoice date", "this": nice_date(f["invoice_date"]), "other": nice_date(e["invoice_date"]), "same": when == old_date},
                {"label": "Service month", "this": f["service_period"] or "Not given", "other": e.get("service_period") or "Not given", "same": same_month},
                {"label": "Order", "this": order["id"] if order else "None", "other": e.get("po_id") or "None", "same": same_order},
                {"label": "Total", "this": inr(f["total"]), "other": inr(e["total"]), "same": same_amount},
            ]
        done = "paid" if e.get("status") == "paid" else "approved"
        settled = f"{done} on {nice_date(e['settled_on'])}"
        if same_number and same_amount:
            text = f"Invoice {e['invoice_number']} for the same amount was already {settled}."
            return check("duplicate", "Repeat invoice", "fail", text, "invoice_number"), {"entry": e, "rows": rows(), "exact": True, "settled": settled}
        if same_amount and not other_month and (near_number or (same_month and same_order)):
            clue = [w for w, ok in (("almost the same number", near_number), ("the same service month", same_month), ("the same order", same_order), ("the same amount", True)) if ok]
            text = f"This is {e['invoice_number']} again, with a new number and date. It has {join_words(clue)}, and we {done} it on {nice_date(e['settled_on'])}."
            return check("duplicate", "Repeat invoice", "fail", text, "invoice_number", f["invoice_number"], e["invoice_number"], ("This invoice", "Already " + done)), {"entry": e, "rows": rows(), "exact": False, "settled": settled}
        if same_number:
            text = f"We already have {e['invoice_number']} from this vendor, but for {inr(e['total'])}. This one asks for {inr(f['total'])}."
            return check("number_reused", "Repeat invoice", "review", text, "invoice_number", inr(f["total"]), inr(e["total"])), {"entry": e, "rows": rows(), "exact": False, "settled": settled}
        if same_amount and same_order and near_date and not other_month:
            text = f"Same order and same amount as {e['invoice_number']}, dated {nice_date(e['invoice_date'])}. It could be a repeat."
            return check("maybe_repeat", "Repeat invoice", "review", text, "total", f["invoice_number"], e["invoice_number"]), {"entry": e, "rows": rows(), "exact": False, "settled": settled}
        if same_amount and other_month:
            normal_repeat = e
    if normal_repeat:
        e = normal_repeat
        text = f"The amount is the same as {e['invoice_number']}, but that one was for {e['service_period']} and this is for {f['service_period']}. That's a normal monthly bill."
        return check("duplicate", "Repeat invoice", "pass", text, "invoice_number"), None
    return check("duplicate", "Repeat invoice", "pass", f"We haven't seen this invoice from {v['name']} before.", "invoice_number"), None


def compare_prices(ctx):
    f, order, checks = ctx["fields"], ctx["order"], []
    seen, prices, worst = {}, {}, None
    for line in f["lines"]:
        best = max(order["lines"], key=lambda o: item_match(o["item"], line["description"]))
        if item_match(best["item"], line["description"]) < 0.5:
            checks.append(check("not_ordered", "Items", "review", f"\"{line['description']}\" isn't on {order['id']}.", "lines", line["description"], join_words(o["item"] for o in order["lines"])))
            continue
        seen.setdefault(best["item"], 0)
        seen[best["item"]] += line["quantity"] or 0
        price = line["unit_price"]
        if price and f["tax_included"] and f["tax_rate"]:
            price = price / (1 + f["tax_rate"] / 100)  # Orders are before tax, so take the tax out first.
        if price is None and line["quantity"] and ctx["net"] and len(f["lines"]) == 1:
            price = ctx["net"] / line["quantity"]
        if price:
            prices[best["item"]] = price
            change = (price - best["unit_price"]) / best["unit_price"]
            if worst is None or change > worst[0]:
                worst = (change, best, price)
    if seen and not checks:
        checks.append(check("not_ordered", "Items", "pass", "Everything billed is on the order." if len(order["lines"]) > 1 else f"It's what we ordered: {order['lines'][0]['item']}.", "lines"))
    if worst:
        change, line, price = worst
        if change > rules.PRICE_TOLERANCE + 1e-9:
            checks.append(check("price", "Prices", "review", f"{line['item']} costs {inr(price)}, but we agreed {inr(line['unit_price'])}. That's {change * 100:.1f}% more, and our limit is 2%.", "lines", inr(price), inr(line["unit_price"]), ("On the invoice", "On the order")))
        elif change > 0.0005:
            checks.append(check("price", "Prices", "pass", f"{line['item']} costs {inr(price)} instead of {inr(line['unit_price'])}. That's {change * 100:.1f}% more, inside our 2% limit.", "lines", inr(price), inr(line["unit_price"])))
        else:
            checks.append(check("price", "Prices", "pass", "Prices are the same as on the order.", "lines"))
    ctx["quantity"] = sum(seen.values()) if seen else None
    ctx["billed"], ctx["prices"] = seen, prices
    return checks


def compare_total(ctx):
    """Add this invoice to everything already billed on the order, then compare with the order."""
    order, net = ctx["order"], ctx["net"] or 0
    before = sum(e["net"] for e in billed_on(order["id"], ctx["ledger"]))
    value, after = order_value(order), before + net
    ordered, unit = order_quantity(order)
    billed_units = sum(e.get("quantity") or 0 for e in billed_on(order["id"], ctx["ledger"]))
    this_units = ctx.get("quantity") if unit else None
    usage = {"order": order["id"], "value": value, "before": before, "this": net, "after": after, "limit": round(value * (1 + rules.PRICE_TOLERANCE), 2),
             "unit": unit, "ordered": ordered, "before_units": billed_units if unit else None, "this_units": this_units,
             "earlier": [{"invoice_number": e["invoice_number"], "net": e["net"], "quantity": e.get("quantity")} for e in billed_on(order["id"], ctx["ledger"])]}
    left_units = (ordered - billed_units) if unit else None
    if after > usage["limit"] + rules.ROUNDING:
        over = after - value
        if unit and this_units and billed_units + this_units > ordered:
            extra = billed_units + this_units - ordered
            text = f"The order is for {plural(ordered, unit)}. {number(billed_units)} are already billed and this invoice adds {number(this_units)}, which makes {number(billed_units + this_units)}. That's {plural(extra, unit)}, or {inr(over)}, too much."
        elif before:
            text = f"The order is worth {inr(value)}. With earlier invoices, this one takes it to {inr(after)}, which is {inr(over)} too much."
        else:
            text = f"The order is worth {inr(value)}, but this invoice is for {inr(net)} before tax. That's {inr(over)} too much."
        usage["left_units"], usage["left_value"] = left_units, max(0, value - before)
        return check("over_order", "Order total", "review", text, "total", inr(after), inr(value), ("Billed in total", "The order allows")), usage
    if before:
        text = f"{inr(before)} was billed before. With this invoice it's {inr(after)} of {inr(value)}, so there's room."
    elif abs(after - value) < 1:
        text = f"It uses the order exactly: {inr(net)}."
    elif after > value:
        text = f"It's {inr(after - value)} over the {inr(value)} order, or {(after - value) / value * 100:.2g}%. That's inside our 2% limit."
    else:
        text = f"It uses {inr(net)} of the {inr(value)} order."
    return check("over_order", "Order total", "pass", text, "total"), usage


def compare(ctx):
    checks, repeat, usage = [], None, None
    first, repeat = compare_with_paid(ctx)
    if first:
        checks.append(first)
    if ctx["order"] and ctx["fields"]["currency"] == COMPANY["currency"]:
        checks += compare_prices(ctx)
        total_check, usage = compare_total(ctx)
        checks.append(total_check)
    elif not ctx["order"]:
        checks.append(check("no_order", "Order total", "note", "There's no confirmed order to compare prices with."))
    if ctx["fields"]["total"] and ctx["fields"]["total"] > rules.AUTO_APPROVE_LIMIT:
        checks.append(check("high_value", "Approval limit", "review", f"{inr(ctx['fields']['total'])} is above {inr(rules.AUTO_APPROVE_LIMIT)}, so a person has to sign.", "total"))
    elif ctx["fields"]["total"]:
        checks.append(check("high_value", "Approval limit", "pass", f"It's under {inr(rules.AUTO_APPROVE_LIMIT)}, so it doesn't need a signature.", "total"))
    ctx["usage"], ctx["repeat"] = usage, repeat

    ids = {c["id"]: c for c in checks if c["result"] in ("review", "fail")}
    if "duplicate" in ids:
        summary = f"We already {'paid' if repeat['entry'].get('status') == 'paid' else 'approved'} this as {repeat['entry']['invoice_number']}."
    elif "over_order" in ids:
        summary = f"Not a repeat, but it goes past the total of {ctx['order']['id']}."
    elif ids:
        summary = next(iter(ids.values()))["text"]
    elif ctx["order"]:
        summary = "Not a repeat, and the prices and total fit the order."
    else:
        summary = "Not a repeat. There's no order to compare it with."
    return stage("compare", "Compare with the order", summary, checks, usage=usage, repeat=repeat)


# ---- Stage 6 ------------------------------------------------------------------------------------------
def billed_before(order, item, ledger):
    """How many of one item earlier invoices on this order already billed."""
    total = 0
    for e in billed_on(order["id"], ledger):
        if e.get("lines"):
            total += sum(line["quantity"] or 0 for line in e["lines"] if line["item"] == item)
        elif len(order["lines"]) == 1:
            total += e.get("quantity") or 0
    return total


def check_delivery(ctx):
    """The three-way match: what we ordered, what the warehouse counted, and what the invoice bills."""
    order, title = ctx["order"], "Check the delivery"
    if not order:
        return stage("delivery", title, "There's no confirmed order, so there's no delivery to look up.", [check("no_delivery", "Warehouse count", "note", "There's no confirmed order to look up.")])
    if is_service(order):
        text = f"{order['id']} is for a service, so there's nothing for the warehouse to count."
        return stage("delivery", title, text, [check("no_delivery", "Warehouse count", "note", text)])
    items, mine = counted(order, ctx["receipts"])
    if not mine:
        text = f"The warehouse hasn't counted anything for {order['id']} yet."
        return stage("delivery", title, text, [check("not_received", "Warehouse count", "review", text)], delivery={"rows": [], "receipts": [], "order": order["id"]})

    rows = []
    for line in order["lines"]:
        billed = (ctx.get("billed") or {}).get(line["item"])
        if billed == 0 or not ctx.get("billed"):  # It doesn't say how many, or its rows can't be read. So expect the whole order.
            billed = line["quantity"]
        if ctx["resolved"].get("over_order") == "part" and len(order["lines"]) == 1:  # A person already cut it back to what the order allows.
            billed = min(billed, (ctx.get("usage") or {}).get("left_units") or billed)
        got, before = items[line["item"]], billed_before(order, line["item"], ctx["ledger"])
        free = max(0, got["good"] - before)
        rows.append({"item": line["item"], "unit": line["unit"], "ordered": line["quantity"], **got, "before": before, "billed": billed or 0, "pay": min(billed or 0, free)})
    last = mine[-1]
    checks = [check("counted", "Warehouse count", "pass", f"{last['by']} counted it on {nice_date(last['date'])}, receipt {last['id']}." if len(mine) == 1 else f"Counted {len(mine)} times. The last was {last['id']} on {nice_date(last['date'])}, by {last['by']}.")]
    billed = [r for r in rows if r["billed"]]
    lacking = [r for r in billed if r["arrived"] < r["ordered"]]
    checks.append(check("all_arrived", "Everything arrived", "note" if lacking else "pass",
                        "; ".join(f"{number(r['arrived'])} of {plural(r['ordered'], r['unit'])} arrived" for r in (lacking or billed)) + "."))
    broken = [r for r in billed if r["damaged"]]
    checks.append(check("condition", "Good condition", "note" if broken else "pass", "; ".join(f"{plural(r['damaged'], r['unit'])} arrived damaged" for r in broken) + "." if broken else "Nothing arrived damaged."))
    short = [r for r in billed if r["pay"] < r["billed"] - 1e-9]
    if short:
        r = short[0]
        why = [f"{number(r['ordered'] - r['arrived'])} didn't arrive"] if r["arrived"] < r["ordered"] else []
        why += [f"{number(r['damaged'])} were damaged"] if r["damaged"] else []
        why += [f"{number(r['before'])} were billed before"] if r["before"] else []
        text = f"It bills {plural(r['billed'], r['unit'])} of {r['item']}, but only {number(r['pay'])} are fit to pay for" + (f": {join_words(why)}." if why else ".") + (f" {len(short) - 1} more item{'s' if len(short) > 2 else ''} came up short." if len(short) > 1 else "")
        checks.append(check("short_delivery", "Billed for what arrived", "review", text, "lines", plural(r["billed"], r["unit"]), plural(r["pay"], r["unit"]), ("Billed", "Arrived in good condition")))
        summary = f"Only {number(r['pay'])} of the {plural(r['billed'], r['unit'])} it bills arrived in good condition."
    else:
        fine = [plural(r["good"], r["unit"]) for r in billed]
        fine = join_words(fine if len(fine) <= 3 else fine[:2] + [f"{len(fine) - 2} more items"])
        checks.append(check("short_delivery", "Billed for what arrived", "pass", f"The warehouse counted {fine} in good condition. That covers everything billed.", "lines"))
        summary = "The warehouse counted it, and everything billed arrived in good condition."
    ctx["delivery"] = rows
    return stage("delivery", title, summary, checks, delivery={"rows": rows, "receipts": [{k: r[k] for k in ("id", "date", "by", "note")} for r in mine], "order": order["id"]})
