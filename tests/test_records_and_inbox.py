"""Checks the imports, the connected sheet and the inbox without the AI, Google or the internet.
Run:  python tests/test_records_and_inbox.py"""
import sys
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from desk import importer, inbox
from desk.records import Book
from desk.store import History

EXCEL = ROOT / "samples" / "excel"
MATCHES = dict(vendor=1, raised=2, order_number=3, item=4, unit=5, quantity=6, unit_price=7)


def pretend_ai(parts, prompt, schema, models=None, limit=0):
    return {"kind": "orders", "heading_row": 3, "columns": [{"field": f, "column": c} for f, c in MATCHES.items()]}, "gemini-3.5-flash-lite", []


importer.ask_gemini = pretend_ai


def refused(work, *words):
    try:
        work()
    except (importer.ImportProblem, inbox.InboxProblem) as problem:
        assert all(w.lower() in str(problem).lower() for w in words), f"wanted {words} in: {problem}"
        return
    raise AssertionError("this should have been refused")


def test_ready_made_file_changes_nothing():
    plan = importer.from_file((EXCEL / "orchid-vale-records.xlsx").read_bytes(), "orchid-vale-records.xlsx", History())
    assert {r["kind"] for r in plan["report"]} == {"orders", "vendors", "paid"}
    assert not any(r["new"] or r["changed"] or r["problems"] for r in plan["report"])
    print("ok   our own file is read back without a single difference")


def test_untidy_file():
    h = History()
    plan = importer.from_file((EXCEL / "messy-orders-example.xlsx").read_bytes(), "messy.xlsx", h)
    report = plan["report"][0]
    assert report["new"] == ["PO-7008", "PO-7009", "PO-7010"] and [c["name"] for c in report["changed"]] == ["PO-7006"]
    assert [p["row"] for p in report["problems"]] == [10, 11]
    assert Book.current(h).order("PO-7008") is None
    print("ok   untidy file: 3 new, 1 changed, 2 rows left out, nothing saved before the yes")
    importer.confirm(plan["token"], h)
    book = Book.current(h)
    assert book.order("PO-7008") and book.order("PO-7006")["lines"][0]["quantity"] == 12000 and book.order("PO-7001")
    refused(lambda: importer.confirm(plan["token"], h), "expired")
    print("ok   saved after the yes, and only once")
    importer.restore(h)
    assert Book.current(h).order("PO-7008") is None
    print("ok   demo records restored")


def test_connected_sheet_is_the_main_copy():
    h, tidy = History(), importer.read_file((EXCEL / "orchid-vale-records.xlsx").read_bytes(), "x.xlsx")
    importer.read_google_sheet = lambda link: (tidy, "Orchid Vale records")
    link = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcd/edit"
    importer.confirm(importer.from_sheet(link, h)["token"], h)
    importer.typed_order({"order_number": "7044", "vendor_id": Book.current(h).vendors[0]["id"], "lines": [{"item": "Tape", "quantity": "5", "unit": "roll", "unit_price": "10"}]}, h)
    assert Book.current(h).order("PO-7044")
    changes = importer.refresh(h)
    assert changes == ["PO-7044 removed"] and Book.current(h).order("PO-7044") is None
    print("ok   a refresh makes the records match the sheet again")


def test_typed_orders():
    h = History()
    line = {"item": "Tape", "quantity": "5", "unit": "roll", "unit_price": "10"}
    refused(lambda: importer.typed_order({"vendor_id": "V-101", "lines": [line]}, h), "number")
    refused(lambda: importer.typed_order({"order_number": "PO-1", "vendor_id": "nobody", "lines": [line]}, h), "vendor")
    refused(lambda: importer.typed_order({"order_number": "PO-1", "vendor_id": "V-101", "lines": [dict(line, quantity="-5")]}, h), "quantity")
    refused(lambda: importer.typed_order({"order_number": "PO-1", "vendor_id": "V-101", "lines": []}, h), "item")
    print("ok   incomplete orders are refused with a reason")


def test_demo_changes_expire():
    h, kept = History(), []
    real = h.set_value
    h.set_value = lambda name, value, seconds=None: (kept.append((name, seconds)), real(name, value, seconds))[1]
    importer.typed_order({"order_number": "PO-7050", "vendor_id": "V-101", "lines": [{"item": "Tape", "quantity": "5", "unit_price": "10"}]}, h)
    assert kept == [("records", 6 * 60 * 60)]
    book = Book.current(h)
    book.source = {"kind": "sheet", "name": "Ours", "url": "x"}
    book.save(h)
    assert kept[-1] == ("records", None)
    print("ok   typed changes expire, a connected sheet doesn't")


def email_with(name, data, kind=("application", "pdf")):
    m = EmailMessage()
    m["From"], m["Subject"], m["Date"], m["Message-ID"] = "Ritu Malhotra <ritu@bluepeak.test>", "Invoice", "Thu, 31 Dec 2026 10:00:00 +0530", "<1@x>"
    m.set_content("Attached.")
    m.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=name)
    return m


def test_emails():
    items = [i for i, _ in inbox._items(7, email_with("bill <b>.pdf", b"%PDF-1.4 x"))]
    assert len(items) == 1 and items[0]["file"] == "bill b.pdf" and items[0]["received_at"].startswith("2026-12-31T04:30")
    assert not list(inbox._items(8, email_with("logo.png", b"x" * 900, ("image", "png")))), "a small logo isn't an invoice"
    assert not list(inbox._items(9, email_with("notes.txt", b"hello", ("text", "plain"))))
    print("ok   finds the invoice in an email, skips logos and other files")
    shown = inbox.public(items[0])
    assert "ritu@bluepeak.test" not in str(shown) and shown["email"] == "r•••@bluepeak.test"
    print("ok   the sender's address is hidden")


def test_replies():
    h, mail = History(), {"id": "7-0", "email": "sneaky@fraud.test", "message_id": "<1@x>"}
    h.put_items("mail", {"7-0": mail})
    bank = {"mail": {"item": "7-0"}, "decision": {"issue": "bank_account", "email": {"to": "accounts@trivane.example", "subject": "s", "body": "b"}}}
    to, why = inbox.reply_plan(bank, h)
    assert to is None and "on file" in why
    print("ok   when the bank account changed, the sender never gets a reply")
    trip = {"mail": {"item": "7-0"}, "decision": {"issue": "over_order", "email": {"to": "x@y.example", "subject": "s", "body": "b"}}}
    assert inbox.reply_plan(trip, h) == ("sneaky@fraud.test", None)
    h.put_items("mail", {"7-0": {**mail, "email": "no-reply@shop.test"}})
    assert inbox.reply_plan(trip, h)[0] is None
    print("ok   other replies go to the sender, but never to a no-reply address")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    print("\nAll good.")
