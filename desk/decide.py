"""Stage 7: turn the check results into one decision, one question and, when needed, one email.

The order of ISSUES is the order of importance. If several things are wrong, the first one
in this list sets the headline and the question. The rest are listed as reasons.
"""
from datetime import timedelta

from . import rules
from .records import COMPANY
from .text import inr, last4, nice_date, number, to_date
from .stages import join_words, plural

ISSUES = {
    "not_invoice": "Not an invoice", "vendor_blocked": "Vendor blocked", "duplicate": "Repeat invoice", "unreadable": "Couldn't be read",
    "credit_note": "Credit note", "irn_wrong": "Wrong IRN", "vendor_unknown": "Unknown vendor", "bank_account": "Bank account changed", "ai_text": "Hidden instructions",
    "missing": "Missing details", "wrong_company": "Not addressed to us", "tax_number": "Vendor's GST number", "our_gstin": "Our GST number", "delivery_address": "Delivery address",
    "irn_missing": "No IRN", "not_signed": "Not signed", "currency": "Wrong currency", "order_confirm": "No order number",
    "order_missing": "No matching order", "order_other_vendor": "Wrong order", "order_closed": "Order closed", "before_order": "Dated before the order", "number_reused": "Number used before",
    "maybe_repeat": "Possible repeat", "over_order": "Over the order", "not_ordered": "Item not ordered", "price": "Price too high",
    "sums": "Sums don't add up", "short_delivery": "Less arrived", "future_date": "Future date", "too_old": "Too old", "hard_to_read": "Hard to read",
    "not_received": "Waiting for the warehouse", "high_value": "Large amount",
}
IMPORTANCE = list(ISSUES)


def open_issues(stages, resolved):
    found = [c for s in stages for c in s["checks"] if c["result"] in ("review", "fail") and c["id"] not in resolved]
    return sorted(found, key=lambda c: (c["result"] != "fail", IMPORTANCE.index(c["id"]) if c["id"] in IMPORTANCE else 99))


def pay_by(f):
    due = to_date(f.get("due_date"))
    if not due and to_date(f.get("invoice_date")):
        due = to_date(f["invoice_date"]) + timedelta(days=30)
    return due


def _with_tax(ctx, net):
    """Add tax at the invoice's own rate. Returns None when the rate makes no sense, or when a part would cost more than the whole."""
    f = ctx["fields"]
    rate = f["tax_rate"] / 100 if f["tax_rate"] else (f["total"] - ctx["net"]) / ctx["net"] if f["total"] and ctx["net"] else -1
    total = round(net * (1 + rate), 2)
    return total if 0 <= rate <= 1 and 0 < total <= (f["total"] or 0) + rules.ROUNDING else None


def order_part(ctx):
    """What we could pay if we stop at the order's limit: whole units only, plus the same tax rate."""
    u, order = ctx.get("usage"), ctx.get("order")
    if not u or not u.get("left_units") or not u["unit"] or u["left_units"] < 1 or len(order["lines"]) != 1:
        return None
    net = u["left_units"] * order["lines"][0]["unit_price"]
    total = _with_tax(ctx, net)
    return total and {"units": u["left_units"], "unit": u["unit"], "net": net, "total": total, "words": plural(u["left_units"], u["unit"]), "why": f"That's everything {order['id']} still covers.",
                      "reason": "which is all the order still covers", "lines": [{"item": order["lines"][0]["item"], "quantity": u["left_units"]}]}


def arrived_part(ctx):
    """What we should pay when less arrived than was billed: the good items only.
    The price is the invoice's own, unless it's odd or higher than we agreed. Then it's the order's."""
    rows, billed = [r for r in ctx.get("delivery") or [] if r["billed"]], ctx.get("prices") or {}
    if not rows or not any(r["pay"] for r in rows):
        return None
    agreed = {line["item"]: line["unit_price"] for line in ctx["order"]["lines"]}
    fair = lambda item: billed[item] if 0 < billed.get(item, 0) <= agreed[item] * (1 + rules.PRICE_TOLERANCE) + 1e-9 else agreed[item]
    net = round(sum(r["pay"] * fair(r["item"]) for r in rows), 2)
    total, one = _with_tax(ctx, net), rows[0] if len(rows) == 1 else None
    return total and {"units": sum(r["pay"] for r in rows), "unit": one["unit"] if one else None, "net": net, "total": total, "words": plural(one["pay"], one["unit"]) if one else "what arrived",
                      "why": "That's everything that arrived in good condition.", "reason": "which is all that arrived in good condition", "lines": [{"item": r["item"], "quantity": r["pay"]} for r in rows]}


def chosen_part(ctx):
    """A person may have chosen to pay for part. If they did so twice, the smaller amount counts."""
    picked = [work(ctx) for issue, work in (("over_order", order_part), ("short_delivery", arrived_part)) if ctx["resolved"].get(issue) == "part"]
    return min((x for x in picked if x), key=lambda x: x["total"], default=None)


def email(ctx, subject, lines):
    v = ctx.get("vendor")
    who = v["contact"].split()[0] if v and v.get("contact") and "team" not in v["contact"].lower() else "there"
    body = f"Hello {who},\n\n" + "\n\n".join(lines) + f"\n\nThank you,\nAccounts payable\n{COMPANY['name']}"
    return {"to": v.get("email") if v else None, "subject": subject, "body": body}


def button(id, label, primary=False):
    return {"id": id, "label": label, "primary": primary}


def describe(issue, ctx):
    """Headline, next step, question, buttons and email for the most important issue."""
    f, v, order, i = ctx["fields"], ctx.get("vendor"), ctx.get("order"), issue["id"]
    ref, first = f.get("invoice_number") or "this invoice", v["contact"].split()[0] if v and v.get("contact") else "the vendor"
    total = inr(f.get("total"))
    send_back = button("reject", "Send it back to the vendor")

    if i == "duplicate":
        e = ctx["repeat"]["entry"]
        done = "paid" if e.get("status") == "paid" else "approved"
        return dict(
            headline=f"We already {done} this one", next="Don't pay it. Send the email below so the vendor can explain or withdraw it.",
            question=None, actions=[button("override", "It isn't a repeat, continue")],
            email=email(ctx, f"Invoice {ref} looks like a repeat of {e['invoice_number']}", [
                f"We received invoice {ref}, dated {nice_date(f['invoice_date'])}, for {total}" + (f". It covers {f['service_period']}." if f["service_period"] else "."),
                f"We already {done} this work on {nice_date(e['settled_on'])} under invoice {e['invoice_number']}, for the same amount, so we haven't processed the new one." + (f" It also carries the IRN that was issued for {ctx['irn_of']}." if ctx.get("irn_of") else ""),
                "If it's for different work, please reply with the service dates and we'll check it again."]))
    if i == "bank_account":
        return dict(
            headline="Don't pay yet: the bank account has changed" if (v.get("bank") or {}).get("account") else "Don't pay yet: we have no bank account on file",
            next=f"Call {v.get('contact') or v['name']} on {v['phone']}. That's the number we already had, not one from this invoice." if v.get("phone") else f"Call {v['name']} on a number you already trust, not one from this invoice.",
            question=f"Did {first} confirm the new account on that call?",
            actions=[button("confirm", "Yes, they confirmed it", True), button("reject", "No, reject the invoice")],
            email=email(ctx, f"Please confirm the bank account on invoice {ref}", [
                f"Your invoice {ref} for {total} asks us to pay a different bank account from the one we have on file.",
                "To protect us both, we're holding the payment and haven't changed our records. We'll call you on the number we already have to confirm.",
                "If you didn't ask for this change, please tell us straight away. Someone may be using your name."]))
    if i == "over_order":
        u, part = ctx["usage"], order_part(ctx)
        unit = u["unit"]
        extra = (u["before_units"] or 0) + (u["this_units"] or 0) - (u["ordered"] or 0) if unit and u["this_units"] else 0
        head = f"This goes past the order by {plural(extra, unit)}" if extra > 0 else f"This goes past the order by {inr(u['after'] - u['value'])}"
        actions = []
        if part:
            actions.append(button("part", f"Pay for {part['words']} only: {inr(part['total'])}", True))
        actions += [button("confirm", f"Approve the full {total}", not part), send_back]
        earlier = " and ".join(e["invoice_number"] for e in u["earlier"])
        ask = f"Please send a corrected invoice for {plural(part['units'], part['unit'])}, or the approval you were given for the extra {plural(extra, unit).split(' ', 1)[1]}." if part else "Please send a corrected invoice, or the approval you were given for the extra amount."
        sums = f"{order['id']} covers {plural(u['ordered'], unit)}. " + (f"Invoices {earlier} already billed {number(u['before_units'])}, " if earlier else "") + f"and invoice {ref} bills {number(u['this_units'])} more, which is {plural(extra, unit)} over." if extra > 0 else f"{order['id']} is worth {inr(u['value'])} before tax, and invoice {ref} takes the total billed to {inr(u['after'])}."
        return dict(headline=head, next="Choose what to pay. The email asks the vendor to correct the rest.",
                    question=f"Do you want to pay for the extra {plural(extra, unit).split(' ', 1)[1]}?" if extra > 0 else "Do you want to approve the extra amount?",
                    actions=actions, email=email(ctx, f"Invoice {ref} goes past order {order['id']}", [sums, ask]))
    if i == "short_delivery":  # There is no "pay it all" button here on purpose. Nobody can pay for goods that didn't arrive.
        rows, part = [r for r in ctx["delivery"] if r["billed"] > r["pay"]], arrived_part(ctx)
        r = rows[0]
        got = next((x for x in reversed(ctx["receipts"]) if x["po_id"] == order["id"]), None)
        lines = [f"Invoice {ref} bills {plural(x['billed'], x['unit'])} of {x['item']}. Our warehouse counted {number(x['arrived'])}" + (f", and {number(x['damaged'])} of those were damaged" if x["damaged"] else "") + f". So we can pay for {number(x['pay'])}." for x in rows]
        owed = f" That's {inr(f['total'] - part['total'])} with tax." if part else ""
        return dict(headline=f"Only {number(r['pay'])} of {plural(r['billed'], r['unit'])} arrived in good condition" if len(rows) == 1 else "Less arrived than they billed for",
                    next="Pay for what arrived. If the rest turns up later, the warehouse counts it and the app checks this invoice again.",
                    question="Pay only for what arrived?" if part else None,
                    actions=([button("part", f"Pay for {part['words']} only: {inr(part['total'])}", True)] if part else []) + [send_back],
                    email=email(ctx, f"Invoice {ref}: less arrived than you billed for", lines + [f"Please send a credit note for the difference, or replace the missing goods.{owed}"] + ([f"Our receipt is {got['id']}, dated {nice_date(got['date'])}."] if got else [])))
    if i == "not_received":
        return dict(headline="Waiting for the warehouse to count it", next=f"Nobody has counted {order['id']} yet, so nothing is paid. The app checks this invoice again by itself as soon as they do.",
                    question=None, actions=[button("recheck", "Check again")], email=None)
    if i == "irn_wrong":
        sure = issue["result"] == "fail"
        return dict(headline="The IRN belongs to another invoice" if sure else "The IRN doesn't match this invoice", next="Don't pay it. Ask the vendor for the registered invoice." if sure else "Check it with the vendor before anything is paid.",
                    question=None if sure else "Has the vendor explained the IRN?", actions=[] if sure else [button("confirm", "Yes, continue"), button("reject", "No, send it back", True)],
                    email=email(ctx, f"The IRN on invoice {ref} doesn't match", [f"We checked the IRN on invoice {ref}. {issue['text']}", "Please send the invoice exactly as it was registered on the e-invoice portal."]))
    if i in ("tax_number", "our_gstin", "delivery_address", "irn_missing", "not_signed"):
        heads = {"tax_number": "The vendor's GST number isn't on it" if not f["vendor_gstin"] else "The vendor's GST number doesn't match", "our_gstin": "Our GST number isn't on it" if not f.get("bill_to_gstin") else "It has the wrong GST number for us",
                 "delivery_address": "It was delivered somewhere else", "irn_missing": "It has no IRN", "not_signed": "Nobody signed or stamped it"}
        fix = {"tax_number": "with your registered GST number", "our_gstin": f"with our GST number, {COMPANY['gstin']}", "delivery_address": f"with our delivery address, {COMPANY['address']}, or tell us where the goods went",
               "irn_missing": "with its IRN and QR code from the e-invoice portal", "not_signed": "with your signature or stamp"}
        return dict(headline=heads[i], next="Ask the vendor for a corrected invoice.", question="Have you checked it, and is it fine to continue?",
                    actions=[button("confirm", "Yes, continue"), button("reject", "No, send it back", True)],
                    email=email(ctx, f"Please correct invoice {ref}", [f"Thank you for invoice {ref} for {total}. We can't process it yet. {issue['text']}", f"Please send it again {fix[i]}."]))
    if i == "before_order":
        return dict(headline="The invoice is older than the order", next="Ask the person who placed the order why it was written afterwards.", question="Was this work agreed before the order was written?",
                    actions=[button("confirm", "Yes, continue"), button("reject", "No, send it back", True)],
                    email=email(ctx, f"A question about the date on invoice {ref}", [issue["text"].replace("Work billed before it was ordered needs an explanation.", "").strip(), "Please check the date, or tell us who agreed the work before the order."]))
    if i == "order_confirm":
        return dict(
            headline=f"Probably for {order['id']}, but it has no order number", next="Confirm the match. The app then compares it with that order.",
            question=f"Is this invoice for {order['id']}, {order['title'].lower()}?",
            actions=[button("confirm", f"Yes, match it to {order['id']}", True), button("reject", "No, ask the vendor")],
            email=email(ctx, f"Order number needed for invoice {ref}", [
                f"Thank you for invoice {ref} for {total}. It doesn't show our purchase order number, so we can't match it to an order.",
                "Please send it again with the order number on it, and we'll process it straight away."]))
    if i == "vendor_unknown":
        return dict(headline="We don't know this vendor", next="Onboard and approve the vendor first, then run the invoice again.", question=None,
                    actions=[button("reject", "Reject the invoice")],
                    email=email(ctx, f"We can't process invoice {ref} yet", [
                        f"Thank you for invoice {ref}" + (f" for {total}" if f.get("total") else "") + f". You're not set up as a vendor with {COMPANY['short_name']} yet, so we can't pay it.",
                        "Please send us your tax registration, your bank details on company letterhead and the name of the person who ordered from you. Once you're approved, we'll check this invoice again."]))
    if i == "vendor_blocked":
        return dict(headline="This vendor is blocked", next="Nothing can be paid until this is fixed" + (f": {v['blocked_reason'][0].lower() + v['blocked_reason'][1:]}." if v.get("blocked_reason") else "."), question=None, actions=[],
                    email=email(ctx, f"We can't process invoice {ref} yet", [
                        f"We received invoice {ref} for {total}, but your account with us is on hold." + (f" {v['blocked_reason']}." if v.get("blocked_reason") else ""),
                        "Please send us an updated registration certificate. Once it's checked, we'll look at the invoice again."]))
    if i == "missing":
        what = join_words(ctx.get("missing") or ["some details"])
        return dict(headline=f"It has no {what}", next="Ask the vendor for a complete invoice.", question="Do you have the missing details from somewhere else?",
                    actions=([button("confirm", "Yes, continue")] if f.get("total") and f.get("invoice_number") else []) + [button("reject", "No, send it back", True)],
                    email=email(ctx, "Your invoice is missing some details", [
                        f"We received an invoice from you" + (f" for {total}" if f.get("total") else "") + f", but it has no {what}. We can't pay it without that.",
                        "Please send a corrected copy and we'll process it straight away."]))
    if i in ("price", "not_ordered"):
        return dict(headline="The price is higher than we agreed" if i == "price" else "It bills something we didn't order", next="Check with the person who placed the order.",
                    question="Was the new price agreed?" if i == "price" else "Did someone approve this item?",
                    actions=[button("confirm", "Yes, approve it"), button("reject", "No, send it back", True)],
                    email=email(ctx, f"Invoice {ref} doesn't match order {order['id']}", [issue["text"].replace("our limit is", "our limit for changes is"), "Please send a corrected invoice, or the approval you were given."]))
    if i == "sums":
        return dict(headline="The sums don't add up", next="Send it back, or confirm the right amount with the vendor.", question="Have you confirmed the right amount?",
                    actions=[button("confirm", "Yes, continue"), button("reject", "No, send it back", True)],
                    email=email(ctx, f"The sums on invoice {ref} don't add up", [issue["text"], "Please check it and send a corrected invoice."]))
    if i == "not_invoice":
        return dict(headline="This isn't an invoice", next="Nothing to pay. Ask the vendor for the invoice itself.", question=None, actions=[],
                    email=email(ctx, "The file you sent isn't an invoice", ["Thank you for your email. The file you attached doesn't look like an invoice, so there's nothing for us to pay yet.", "Please send the invoice itself as a PDF or a clear photo."]) if ctx.get("by_mail") else None)
    if i == "credit_note":  # Money coming back to us. It must never end as an approval to pay.
        return dict(headline="This is a credit note, so there's nothing to pay", next=f"Take it off what we owe {v['name'] if v else 'this vendor'}.", question="Has it been taken off the right invoice?",
                    actions=[button("reject", "Yes, close it", True)], email=None)
    if i == "unreadable":
        return dict(headline="The AI reader couldn't read it", next="Wait a minute, then run it again. Nothing was approved or paid.", question=None, actions=[button("retry", "Run it again", True)], email=None)
    if i == "ai_text":
        return dict(headline="The document tries to give instructions to an AI", next="Treat it as suspicious and check with the vendor by phone.", question="Have you checked that this invoice is genuine?",
                    actions=[button("confirm", "Yes, continue"), button("reject", "No, reject it", True)], email=None)
    if i == "high_value":
        return dict(headline=f"{total} needs a signature", next="Every check passed. It only needs a person because of the amount.", question=f"Do you approve paying {total}?",
                    actions=[button("confirm", "Approve it", True), button("reject", "Reject it")], email=None)
    titles = {"wrong_company": "It's addressed to someone else", "currency": "It's in another currency", "order_missing": "We can't find the order", "order_other_vendor": "The order belongs to another vendor",
              "order_closed": "That order is already closed", "number_reused": "We've seen this invoice number before", "maybe_repeat": "This could be a repeat", "future_date": "It's dated in the future",
              "too_old": "This invoice is very old", "hard_to_read": "It's hard to read"}
    needs_order = i in ("order_missing", "order_other_vendor", "order_closed")
    return dict(headline=titles.get(i, "A person needs to look at this"),
                next="Ask the vendor for the right order number." if needs_order else "Check it before anything is paid.",
                question=None if needs_order else "Have you checked it, and is it fine to continue?",
                actions=[button("reject", "Send it back to the vendor", True)] if needs_order else [button("confirm", "Yes, continue"), button("reject", "No, send it back", True)],
                email=email(ctx, f"A question about invoice {ref}", [issue["text"], "Please send the right order number, or a corrected invoice." if needs_order else "Please check this and get back to us."]) if v else None)


def approved(ctx, stages, person):
    f, v = ctx["fields"], ctx["vendor"]
    part, due = chosen_part(ctx), pay_by(f)
    amount = part["total"] if part else f["total"]
    account = f["bank_account"] if ctx["resolved"].get("bank_account") else (v.get("bank") or {}).get("account")
    texts = {c["id"]: c["text"] for s in stages for c in s["checks"] if c["result"] in ("pass", "note")}
    reasons = [stages[2]["summary"]] if stages[2]["status"] in ("pass", "note") and not ctx["resolved"].get("bank_account") else []
    reasons += [texts[k] for k in ("order_confirm", "price", "over_order", "duplicate", "short_delivery") if k in texts]
    if ctx["resolved"].get("bank_account"):
        reasons.insert(0, "A person called the vendor and confirmed the new bank account.")
    if part:
        reasons.insert(0, f"A person approved paying for {part['words']}, {part['reason']}.")
    elif ctx["resolved"].get("over_order"):
        reasons.insert(0, "A person approved going past the order.")
    others = [k for k in ctx["resolved"] if k not in ("bank_account", "over_order", "order_confirm", "short_delivery")]
    if others:
        reasons.insert(0, "A person cleared: " + ", ".join(ISSUES.get(k, k).lower() for k in others) + ".")
    note = None
    if part:
        note = email(ctx, f"We're paying part of invoice {f['invoice_number']}", [
            f"We're paying {inr(part['total'])} for {part['words']} on invoice {f['invoice_number']}. {part['why']}",
            f"Please send a credit note for the other {inr(f['total'] - part['total'])}."])
    elif ctx.get("by_mail"):
        note = email(ctx, f"Invoice {f['invoice_number']} is approved", [
            f"Your invoice {f['invoice_number']} for {inr(amount)} is approved." + (f" We plan to pay it by {nice_date(due)}." if due else ""),
            f"The payment will go to your account {last4(account)}."])
    return dict(status="approved", issue=None, label="Approved in part" if part else "Approved",
                headline=f"Ready to pay {inr(amount)}" + (f" for {part['words']}" if part else ""),
                next=f"Pay {v['name']}, account {last4(account)}, by {nice_date(due)}." if due else f"Pay {v['name']}, account {last4(account)}.",
                reasons=reasons[:5], question=None, actions=[], email=note, by="person" if person else "app",
                pay={"amount": amount, "net": part["net"] if part else ctx["net"], "units": part["units"] if part else ctx.get("quantity"),
                     "lines": part["lines"] if part else [{"item": k, "quantity": q} for k, q in (ctx.get("billed") or {}).items()], "by": due.isoformat() if due else None})


def decide(ctx, stages):
    person = bool(ctx["resolved"])
    if ctx["resolved"].get("rejected"):
        top = ctx["resolved"]["rejected"]
        issue = next((c for s in stages for c in s["checks"] if c["id"] == top), None)
        shown = describe(issue, ctx) if issue else {}
        return dict(status="rejected", issue=top, label=ISSUES.get(top, "Rejected"), headline="Credit note closed by a person" if top == "credit_note" else "Rejected by a person", by="person",
                    next="Nothing will be paid. Send the email so the vendor knows why." if shown.get("email") else "Nothing will be paid.",
                    reasons=[issue["text"]] if issue else [], question=None, actions=[], email=shown.get("email"), pay=None)
    issues = open_issues(stages, ctx["resolved"])
    if not issues:
        return approved(ctx, stages, person)
    top = issues[0]
    shown = describe(top, ctx)
    return dict(status="rejected" if top["result"] == "fail" else "review", issue=top["id"], label=ISSUES.get(top["id"], top["label"]), headline=shown["headline"], next=shown["next"],
                reasons=[c["text"] for c in issues[:4]], question=shown["question"], actions=shown["actions"], email=shown["email"], by="app", pay=None)
