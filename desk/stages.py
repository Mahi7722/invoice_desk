"""Stages 2 to 5: the checks. Plain rules, no AI, so the same invoice always gets the same answer.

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
from .text import (close_numbers, digits, inr, item_match, last4, name_match, nice_date, number, squash, to_date)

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


def check_invoice(ctx):
    f, checks = ctx["fields"], []
    names = {"vendor_name": "the vendor's name", "invoice_number": "an invoice number", "invoice_date": "a date", "total": "a total"}
    missing = [names[k] for k in names if not f[k]]
    if missing:
        checks.append(check("missing", "Key details", "review", f"The invoice has no {join_words(m.replace('an ', '').replace('a ', '') for m in missing)}. We can't pay without it.",
                            found="Missing " + join_words(m.replace("an ", "").replace("a ", "") for m in missing), expected="Vendor, number, date and total"))
    else:
        checks.append(check("missing", "Key details", "pass", "Vendor, invoice number, date and total are all there.", "invoice_number"))

    to = f["bill_to_name"]
    if to and name_match(to, COMPANY["name"]) < 0.6:
        checks.append(check("wrong_company", "Addressed to us", "review", f"It's addressed to {to}, not {COMPANY['short_name']}.", None, to, COMPANY["name"]))
    elif to:
        checks.append(check("wrong_company", "Addressed to us", "pass", f"It's addressed to {COMPANY['short_name']}."))

    if f["currency"] != COMPANY["currency"]:
        checks.append(check("currency", "Currency", "review", f"The invoice is in {f['currency']}, but our orders are in {COMPANY['currency']}.", "total", f["currency"], COMPANY["currency"]))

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

    when, today = to_date(f["invoice_date"]), date.today()
    if when:
        if when > today + timedelta(days=1):
            checks.append(check("future_date", "Date", "review", f"It's dated {nice_date(when)}, which is in the future.", "invoice_date"))
        elif (today - when).days > rules.MAX_AGE_DAYS:
            checks.append(check("too_old", "Date", "review", f"It's dated {nice_date(when)}, more than {rules.MAX_AGE_DAYS} days ago. Old invoices are often repeats.", "invoice_date"))
        else:
            checks.append(check("too_old", "Date", "pass", f"It's dated {nice_date(when)}, so it's recent.", "invoice_date"))

    if f["legibility"] == "poor":
        checks.append(check("hard_to_read", "Legibility", "review", "The picture is hard to read, so the numbers need a second look.", None))
    elif f["unsure_fields"]:
        checks.append(check("hard_to_read", "Legibility", "note", "The AI wasn't fully sure about: " + ", ".join(x.replace("_", " ") for x in f["unsure_fields"][:4]) + ".", f["unsure_fields"][0]))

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


def check_vendor(ctx):
    f, checks = ctx["fields"], []
    v = ctx["vendor"] = find_vendor(f, ctx["book"].vendors)
    if not v:
        text = f"{f['vendor_name'] or 'This vendor'} isn't in our vendor list, so we can't pay them yet."
        checks.append(check("vendor_unknown", "Approved vendor", "review", text, "vendor_name", f["vendor_name"], "A vendor on our list"))
    elif v["status"] == "blocked":
        checks.append(check("vendor_blocked", "Approved vendor", "fail", f"{v['name']} is blocked. {v.get('blocked_reason') or 'Our records don\'t say why'}.", "vendor_name"))
    else:
        checks.append(check("vendor_unknown", "Approved vendor", "pass", f"{v['name']} has been an approved vendor since {to_date(v['since']).year}." if to_date(v.get("since")) else f"{v['name']} is an approved vendor.", "vendor_name"))

    if v and f["vendor_gstin"] and v.get("gstin"):
        same = v["gstin"] == f["vendor_gstin"]
        checks.append(check("tax_number", "Tax number", "pass" if same else "note",
                            "The tax number (GSTIN) matches our records." if same else "The name matches, but the tax number (GSTIN) is slightly different from ours. On a scan this is usually a reading slip.",
                            "vendor_gstin", f["vendor_gstin"], v["gstin"]))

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
    if f["notes"] and AI_WORDS.search(f["notes"]):
        checks.append(check("ai_text", "Hidden instructions", "review", "The document contains text aimed at an AI system. It had no effect, because the AI only reads and fixed rules decide.", "notes"))

    bad = [c for c in checks if c["result"] in ("review", "fail")]
    if bad and bad[0]["id"] == "bank_account":
        summary = f"{v['name']} is approved, but the bank account isn't the one on file." if ours else f"{v['name']} is approved, but we have no bank account on file."
    else:
        summary = bad[0]["text"] if bad else f"{v['name']} is approved, and the payment details match."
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
            return stage("order", title, f"It quotes {hit['id']}, {hit['title'][0].lower() + hit['title'][1:]}.", checks)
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
        return stage("order", title, f"A person confirmed {best['order']}.", checks, candidates=ranked)
    if sure:
        ctx["order"] = ctx["book"].order(best["order"])
        checks.append(check("order_confirm", "Likely order", "review", f"The items, quantity and amount point to {best['order']}, {best['title'].lower()} ({round(best['score'] * 100)}% match). Without an order number, a person always confirms.", "lines",
                            "No order number", f"{best['order']} ({round(best['score'] * 100)}% match)", ("On the invoice", "Best match")))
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
    seen, worst = {}, None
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
            change = (price - best["unit_price"]) / best["unit_price"]
            if worst is None or change > worst[0]:
                worst = (change, best, price)
    if worst:
        change, line, price = worst
        if change > rules.PRICE_TOLERANCE + 1e-9:
            checks.append(check("price", "Prices", "review", f"{line['item']} costs {inr(price)}, but we agreed {inr(line['unit_price'])}. That's {change * 100:.1f}% more, and our limit is 2%.", "lines", inr(price), inr(line["unit_price"]), ("On the invoice", "On the order")))
        elif change > 0.0005:
            checks.append(check("price", "Prices", "pass", f"{line['item']} costs {inr(price)} instead of {inr(line['unit_price'])}. That's {change * 100:.1f}% more, inside our 2% limit.", "lines", inr(price), inr(line["unit_price"])))
        else:
            checks.append(check("price", "Prices", "pass", "Prices are the same as on the order.", "lines"))
    ctx["quantity"] = sum(seen.values()) if seen else None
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
    return stage("compare", "Compare", summary, checks, usage=usage, repeat=repeat)
