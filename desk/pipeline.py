"""Runs one invoice through the six stages and reports each one the moment it finishes."""
import base64
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone

from . import stages as st
from .decide import decide
from .reader import ReaderUnavailable, read_invoice
from .records import Book
from .text import inr, nice_date, to_date

TITLES = [("read", "Read the invoice"), ("invoice", "Check the invoice"), ("vendor", "Check the vendor"),
          ("order", "Find the purchase order"), ("compare", "Compare"), ("decide", "Decide")]
SHOWN = [("vendor_name", "Vendor"), ("invoice_number", "Invoice number"), ("invoice_date", "Invoice date"), ("po_number", "Order number"),
         ("service_period", "Service month"), ("lines", "Items"), ("total", "Total"), ("tax", "Tax"), ("bank_account", "Bank account"), ("notes", "Message")]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def shown_fields(f):
    """What the reader found, in the words the screen uses."""
    rate = f" at {f['tax_rate']:g}%" if f["tax_rate"] else ""
    tax = f"Included in the price{rate}" if f["tax_included"] else (inr(f["tax_amount"]) + rate if f["tax_amount"] else None)
    first = f["lines"][0]["description"] if f["lines"] else None
    more = f", and {len(f['lines']) - 1} more" if len(f["lines"]) > 1 else ""
    values = {"vendor_name": f["vendor_name"], "invoice_number": f["invoice_number"], "invoice_date": nice_date(f["invoice_date"]) if f["invoice_date"] else None,
              "po_number": f["po_number"], "service_period": f["service_period"], "lines": first + more if first else None, "total": inr(f["total"]) if f["total"] is not None else None,
              "tax": tax, "bank_account": f"{f['bank_name'] + ', ' if f['bank_name'] else ''}{f['bank_account']}" if f["bank_account"] else None, "notes": f["notes"]}
    always = {"vendor_name", "invoice_number", "invoice_date", "po_number", "total"}
    return [{"field": k, "label": label, "value": values[k], "unsure": k in f["unsure_fields"]} for k, label in SHOWN if values[k] or k in always]


def read_stage(f, reading, info):
    kind = {"credit_note": "a credit note", "quotation": "a quotation", "receipt": "a receipt", "statement": "a statement", "delivery_note": "a delivery note"}.get(f["document_type"], "something else")
    checks = []
    if f["document_type"] == "credit_note":
        checks.append(st.check("credit_note", "Document type", "review", "This is a credit note. It lowers what we owe, so a person should apply it to the right invoice."))
    elif f["document_type"] == "invoice" and (f["total"] or 0) < 0:
        checks.append(st.check("credit_note", "Document type", "review", "The total is below zero, so this works like a credit note. It lowers what we owe instead of asking for money.", "total"))
    elif f["document_type"] != "invoice":
        checks.append(st.check("not_invoice", "Document type", "fail", f"This looks like {kind}, not an invoice."))
    found = shown_fields(f)
    count = sum(1 for x in found if x["value"])
    if reading["how"] == "live":
        summary = f"{reading['reader']} read {count} details in {reading['seconds']} s."
        if info["is_picture"]:
            summary = f"This is a picture with no text inside. {reading['reader']} read {count} details by sight in {reading['seconds']} s."
    elif reading["how"] == "earlier":
        summary = "The AI reader was busy, so we reused an earlier reading of this exact file."
    else:
        summary = "The AI reader wasn't available, so this used the saved reading of this sample."
    if checks:
        summary = checks[0]["text"]
    out = st.stage("read", "Read the invoice", summary, checks, fields=found, reading=reading)
    if reading["how"] != "live" and out["status"] == "pass":
        out["status"] = "note"
    return out


def run_checks(ctx, on_start=lambda key: None):
    """Stages 2 to 5, one at a time."""
    for key, work in (("invoice", st.check_invoice), ("vendor", st.check_vendor), ("order", st.find_order), ("compare", st.compare)):
        on_start(key)
        started = time.perf_counter()
        result = work(ctx)
        result["ms"] = round((time.perf_counter() - started) * 1000, 2)
        for c in result["checks"]:
            if c["id"] in ctx["resolved"] and c["result"] in ("review", "fail"):
                c["settled"] = True
        left = [c["result"] for c in result["checks"] if not c.get("settled")]
        if len(left) < len(result["checks"]):
            result["status"] = max(left, key=st.RANK.get, default="note")
            result["status"] = "note" if result["status"] == "pass" else result["status"]
        yield result


def ledger_for(run, book, history):
    """Everything already settled. Samples don't see earlier runs, so a demo gives the same answer every time.
    Real invoices do, so the same one arriving twice is caught."""
    return book.paid + ([e for e in history.ledger() if e.get("run_id") != run["id"]] if run["source"] != "sample" else [])


def summary_of(run):
    d, f = run["decision"], run.get("fields") or {}
    return {"id": run["id"], "at": run["at"], "source": run["source"], "name": run["name"], "vendor": run.get("vendor_name") or f.get("vendor_name"), "invoice_number": f.get("invoice_number"),
            "total": f.get("total"), "currency": f.get("currency", "INR"), "status": d["status"], "issue": d["issue"], "label": d["label"], "by": d["by"], "seconds": run["seconds"],
            "paid": (d.get("pay") or {}).get("amount"), "question": d.get("question"),
            "pay_by": (d.get("pay") or {}).get("by"), "paid_on": (run.get("payment") or {}).get("paid_on"), "from": (run.get("mail") or {}).get("name")}


def ledger_entry(run, ctx):
    f, pay = ctx["fields"], run["decision"]["pay"]
    return {"run_id": run["id"], "invoice_number": f["invoice_number"], "vendor_id": ctx["vendor"]["id"], "po_id": ctx["order"]["id"] if ctx.get("order") else None, "invoice_date": f["invoice_date"],
            "service_period": f["service_period"], "quantity": pay["units"], "net": pay["net"], "total": pay["amount"], "status": "approved", "settled_on": date.today().isoformat()}


def process(data, info, name, source, sample_id, history, save=True, models=None, mail=None):
    """A generator: yields one small message per step, so the screen can follow along live."""
    run = {"id": datetime.now(timezone.utc).strftime("%y%m%d") + secrets.token_hex(4), "at": now(), "source": source, "sample": sample_id, "name": name, "mime": info["mime"], "pages": info["pages"],
           "is_picture": info["is_picture"], "stages": [], "resolved": {}, "audit": []}
    run["file_url"] = f"/samples/{sample_id}.pdf" if sample_id else f"/api/runs/{run['id']}/file"
    if mail:
        run["mail"] = mail
    begun = time.time()

    def log(who, what):
        run["audit"].append({"at": now(), "who": who, "what": what})

    log("Invoice Desk", f"Received the sample \"{name}\"" if sample_id else f"Received {name}" + (f" by email from {mail['name']}" if mail else ""))
    yield {"event": "start", "run": {k: run[k] for k in ("id", "at", "name", "source", "file_url", "mime", "pages", "is_picture", "mail") if k in run}}
    yield {"event": "working", "key": "read"}
    book = Book.current(history)
    ctx = {"book": book, "by_mail": bool(mail), "resolved": {}, "ledger": [], "vendor": None, "order": None, "net": None, "fields": None}
    try:
        started = time.time()
        fields, reading = read_invoice(data, info, sample_id, history, models)
        ctx["fields"] = run["fields"] = fields
        run["reading"] = reading
        first = read_stage(fields, reading, info)
        first["ms"] = round((time.time() - started) * 1000)
        log(reading["reader"], "Read the invoice" if reading["how"] == "live" else "Used in place of the AI reader. " + (reading["note"] or ""))
    except ReaderUnavailable as problem:
        first = st.stage("read", "Read the invoice", str(problem), [st.check("unreadable", "AI reader", "review", str(problem))], fields=[], reading={"how": "none", "note": str(problem)})
        first["ms"] = round((time.time() - started) * 1000)
        log("Invoice Desk", "Could not read the invoice")
    run["stages"].append(first)
    yield {"event": "stage", "stage": first, "fields": run.get("fields")}

    if first["status"] in ("fail", "review"):
        for key, title in TITLES[1:5]:
            skipped = {"key": key, "title": title, "status": "skipped", "summary": "Skipped, because of what the first step found.", "checks": [], "extra": {}, "ms": 0}
            run["stages"].append(skipped)
            yield {"event": "stage", "stage": skipped}
        ctx["fields"] = ctx["fields"] or {"invoice_number": None, "total": None}
    else:
        ctx["ledger"] = ledger_for(run, book, history)
        for result in run_checks(ctx):
            yield {"event": "working", "key": result["key"]}
            run["stages"].append(result)
            yield {"event": "stage", "stage": result}

    yield {"event": "working", "key": "decide"}
    finish(run, ctx, begun, log)
    if save:
        if source != "sample":
            history.save_file(run["id"], info["mime"], base64.b64encode(data).decode())
            if run["decision"]["status"] == "approved":
                history.add_to_ledger(run["id"], ledger_entry(run, ctx))
        history.save_run(run, summary_of(run))
    yield {"event": "decision", "run": run}


def finish(run, ctx, begun, log):
    d = decide(ctx, run["stages"])
    run["decision"], run["vendor_name"] = d, (ctx.get("vendor") or {}).get("name")
    word = {"approved": "Approved", "review": "Needs review", "rejected": "Rejected"}[d["status"]]
    tail = f"{word}. {d['headline']}."
    status = {"approved": "pass", "review": "review", "rejected": "fail"}[d["status"]]
    done = {"key": "decide", "title": "Decide", "status": status, "summary": tail, "checks": [], "extra": {}, "ms": 0}
    run["stages"] = [s for s in run["stages"] if s["key"] != "decide"] + [done]
    if begun is not None:
        run["seconds"] = round(time.time() - begun, 1)
    log("Invoice Desk", tail)


def answer(run, action, history):
    """A person clicked a button. Record it, run the rules again with that answer, and decide again."""
    allowed = {a["id"]: a["label"] for a in run["decision"]["actions"]}
    if action not in allowed or action == "retry":
        raise ValueError("That choice isn't available for this invoice any more.")
    issue = run["decision"]["issue"]
    resolved = dict(run["resolved"])
    if action == "reject":
        resolved["rejected"] = issue
    else:
        resolved[issue] = "part" if action == "part" else True
    run["resolved"] = resolved
    run["audit"].append({"at": now(), "who": "A person", "what": allowed[action]})
    book = Book.current(history)
    ctx = {"book": book, "by_mail": bool(run.get("mail")), "resolved": resolved, "ledger": ledger_for(run, book, history), "vendor": None, "order": None, "net": None, "fields": run["fields"]}
    if run["stages"][1]["status"] != "skipped":
        run["stages"] = [run["stages"][0]] + list(run_checks(ctx))
    finish(run, ctx, None, lambda who, what: run["audit"].append({"at": now(), "who": who, "what": what}))
    if run["source"] != "sample" and run["decision"]["status"] == "approved":
        history.add_to_ledger(run["id"], ledger_entry(run, ctx))
    history.save_run(run, summary_of(run))
    return run


def mark_paid(run, paid_on, reference, history):
    """A person says the money has gone out. The app records it. It never moves money itself."""
    if run["decision"]["status"] != "approved":
        raise ValueError("Only approved invoices can be marked as paid.")
    if run.get("payment"):
        raise ValueError("This invoice is already marked as paid.")
    day = to_date(paid_on)
    if not day or day > date.today() + timedelta(days=1):
        raise ValueError("Choose the date it was paid. It can't be in the future.")
    reference = re.sub(r"\s+", " ", str(reference or "")).strip()[:60]
    run["payment"] = {"paid_on": day.isoformat(), "reference": reference or None}
    run["audit"].append({"at": now(), "who": "A person", "what": f"Marked as paid on {nice_date(day)}" + (f", reference {reference}" if reference else "")})
    return _keep_payment(run, history, "paid", day.isoformat())


def undo_paid(run, history):
    if not run.pop("payment", None):
        raise ValueError("This invoice isn't marked as paid.")
    run["audit"].append({"at": now(), "who": "A person", "what": "Undid the payment"})
    return _keep_payment(run, history, "approved", date.today().isoformat())


def _keep_payment(run, history, status, day):
    entry = next((e for e in history.ledger() if e.get("run_id") == run["id"]), None)
    if entry:
        history.add_to_ledger(run["id"], {**entry, "status": status, "settled_on": day})
    history.save_run(run, summary_of(run))
    return run
