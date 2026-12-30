"""Stage 6: turn the check results into one decision, one question and, when needed, one email.

The order of ISSUES is the order of importance. If several things are wrong, the first one
in this list sets the headline and the question. The rest are listed as reasons.
"""
from datetime import timedelta

from .records import COMPANY
from .text import inr, last4, nice_date, number, to_date
from .stages import plural

ISSUES = {
    "not_invoice": "Not an invoice", "vendor_blocked": "Vendor blocked", "duplicate": "Repeat invoice", "unreadable": "Couldn't be read",
    "credit_note": "Credit note", "vendor_unknown": "Unknown vendor", "bank_account": "Bank account changed", "ai_text": "Hidden instructions",
    "missing": "Missing details", "wrong_company": "Not addressed to us", "currency": "Wrong currency", "order_confirm": "No order number",
    "order_missing": "No matching order", "order_other_vendor": "Wrong order", "order_closed": "Order closed", "number_reused": "Number used before",
    "maybe_repeat": "Possible repeat", "over_order": "Over the order", "not_ordered": "Item not ordered", "price": "Price too high",
    "sums": "Sums don't add up", "future_date": "Future date", "too_old": "Too old", "hard_to_read": "Hard to read", "high_value": "Large amount",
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


def part_payment(ctx):
    """What we could pay if we stop at the order's limit: whole units only, plus the same tax rate."""
    u, f = ctx.get("usage"), ctx["fields"]
    if not u or not u.get("left_units") or not u["unit"] or u["left_units"] < 1 or len(ctx["order"]["lines"]) != 1:
        return None
    net = u["left_units"] * ctx["order"]["lines"][0]["unit_price"]
    rate = f["tax_rate"] / 100 if f["tax_rate"] else (f["total"] - ctx["net"]) / ctx["net"]
    if not 0 <= rate <= 1:
        return None
    return {"units": u["left_units"], "unit": u["unit"], "net": net, "total": round(net * (1 + rate), 2)}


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
                f"We already {done} this work on {nice_date(e['settled_on'])} under invoice {e['invoice_number']}, for the same amount, so we haven't processed the new one.",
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
        u, part = ctx["usage"], part_payment(ctx)
        unit = u["unit"]
        extra = (u["before_units"] or 0) + (u["this_units"] or 0) - (u["ordered"] or 0) if unit and u["this_units"] else 0
        head = f"This goes past the order by {plural(extra, unit)}" if extra > 0 else f"This goes past the order by {inr(u['after'] - u['value'])}"
        actions = []
        if part:
            actions.append(button("part", f"Pay for {plural(part['units'], part['unit'])} only: {inr(part['total'])}", True))
        actions += [button("confirm", f"Approve the full {total}", not part), send_back]
        earlier = " and ".join(e["invoice_number"] for e in u["earlier"])
        ask = f"Please send a corrected invoice for {plural(part['units'], part['unit'])}, or the approval you were given for the extra {plural(extra, unit).split(' ', 1)[1]}." if part else "Please send a corrected invoice, or the approval you were given for the extra amount."
        sums = f"{order['id']} covers {plural(u['ordered'], unit)}. " + (f"Invoices {earlier} already billed {number(u['before_units'])}, " if earlier else "") + f"and invoice {ref} bills {number(u['this_units'])} more, which is {plural(extra, unit)} over." if extra > 0 else f"{order['id']} is worth {inr(u['value'])} before tax, and invoice {ref} takes the total billed to {inr(u['after'])}."
        return dict(headline=head, next="Choose what to pay. The email asks the vendor to correct the rest.",
                    question=f"Do you want to pay for the extra {plural(extra, unit).split(' ', 1)[1]}?" if extra > 0 else "Do you want to approve the extra amount?",
                    actions=actions, email=email(ctx, f"Invoice {ref} goes past order {order['id']}", [sums, ask]))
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
        what = (issue["found"] or "").replace("Missing ", "") or "some details"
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
    part, due = ctx["resolved"].get("over_order") == "part" and part_payment(ctx), pay_by(f)
    amount = part["total"] if part else f["total"]
    account = f["bank_account"] if ctx["resolved"].get("bank_account") else (v.get("bank") or {}).get("account")
    texts = {c["id"]: c["text"] for s in stages for c in s["checks"] if c["result"] in ("pass", "note")}
    reasons = [stages[2]["summary"]] if stages[2]["status"] in ("pass", "note") and not ctx["resolved"].get("bank_account") else []
    reasons += [texts[k] for k in ("order_confirm", "price", "over_order", "duplicate") if k in texts]
    if ctx["resolved"].get("bank_account"):
        reasons.insert(0, "A person called the vendor and confirmed the new bank account.")
    if part:
        reasons.insert(0, f"A person approved {plural(part['units'], part['unit'])}, which is all the order still covers.")
    elif ctx["resolved"].get("over_order"):
        reasons.insert(0, "A person approved going past the order.")
    others = [k for k in ctx["resolved"] if k not in ("bank_account", "over_order", "order_confirm")]
    if others:
        reasons.insert(0, "A person cleared: " + ", ".join(ISSUES.get(k, k).lower() for k in others) + ".")
    order = ctx.get("order")
    note = None
    if part:
        note = email(ctx, f"We're paying part of invoice {f['invoice_number']}", [
            f"We're paying {inr(part['total'])} for {plural(part['units'], part['unit'])} on invoice {f['invoice_number']}. That's everything {order['id']} still covers.",
            "Please send a credit note for the rest, or the approval you were given for it."])
    elif ctx.get("by_mail"):
        note = email(ctx, f"Invoice {f['invoice_number']} is approved", [
            f"Your invoice {f['invoice_number']} for {inr(amount)} is approved." + (f" We plan to pay it by {nice_date(due)}." if due else ""),
            f"The payment will go to your account {last4(account)}."])
    return dict(status="approved", issue=None, label="Approved in part" if part else "Approved",
                headline=f"Ready to pay {inr(amount)}" + (f" for {plural(part['units'], part['unit'])}" if part else ""),
                next=f"Pay {v['name']}, account {last4(account)}, by {nice_date(due)}." if due else f"Pay {v['name']}, account {last4(account)}.",
                reasons=reasons[:4], question=None, actions=[], email=note, by="person" if person else "app",
                pay={"amount": amount, "net": part["net"] if part else ctx["net"], "units": part["units"] if part else ctx.get("quantity"), "by": due.isoformat() if due else None})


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
