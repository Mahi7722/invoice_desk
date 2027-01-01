"""The Excel export: who may download it, what's in it, and that nothing from an invoice can run as a formula."""
import io
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
for name in ("GEMINI_API_KEY", "KV_REST_API_URL", "KV_REST_API_TOKEN", "INBOX_EMAIL"):
    os.environ.pop(name, None)

from openpyxl import load_workbook

import app as site
from desk import export


def visitor(role=None):
    browser = site.app.test_client()
    if role:
        login = next(l for l in browser.get("/api/state").get_json()["logins"] if l["role"] == role)
        assert browser.post("/api/login", json={"role": role, "name": login["name"], "password": login["password"]}).status_code == 200
    return browser


def check(browser, sample):
    lines = browser.post("/api/runs", data={"sample": sample}).get_data(as_text=True).strip().split("\n")
    return json.loads(lines[-1])["run"]


def download(browser, query=""):
    answer = browser.get("/api/runs/export" + query)
    assert answer.status_code == 200, answer.get_data(as_text=True)[:200]
    book = load_workbook(io.BytesIO(answer.data))
    head, *rows = list(book["Invoices"].iter_rows(values_only=True))
    return [dict(zip(head, r)) for r in rows], book, answer.headers["Content-Disposition"]


def test_who_may_export():
    assert visitor().get("/api/runs/export").status_code == 401
    assert visitor("warehouse").get("/api/runs/export").status_code == 403
    print("ok   only Finance can export")


def test_what_is_in_it():
    finance = visitor("finance")
    finance.post("/api/runs/clear")
    for sample in ("clean", "short", "duplicate", "waiting", "monthly"):
        check(finance, sample)
    clean = next(r for r in finance.get("/api/runs").get_json()["runs"] if r["invoice_number"] == "BPP/26-27/0482")
    assert finance.post(f"/api/runs/{clean['id']}/paid", json={"paid_on": date.today().isoformat(), "reference": "UTR 4471"}).status_code == 200
    rows, book, name = download(finance)
    assert len(rows) == 5 and name.startswith('attachment; filename="invoice-desk-2') and name.endswith('.xlsx"'), name
    by = {r["Invoice number"]: r for r in rows}
    paid = by["BPP/26-27/0482"]
    assert (paid["Decision"], paid["Reason"], paid["Invoice total"], paid["Amount to pay"], paid["Order"]) == ("Approved", "Every check passed", 237534, 237534, "PO-7001"), paid
    assert paid["Payment reference"] == "UTR 4471" and paid["Paid on"].date() == date.today() and paid["Invoice date"].date() == date(2026, 12, 18), paid
    assert by["APW-324"]["Decision"] == "On hold" and by["LFS-1062-A"]["Decision"] == "Rejected" and by["AGW/2627/118"]["Decision"] == "Needs review"
    assert by["LFS-1062-A"]["Amount to pay"] is None  # A rejected invoice has nothing to pay.
    totals = {r[0]: r[1:] for r in book["Summary"].iter_rows(min_row=6, max_row=11, max_col=3, values_only=True)}
    assert totals["Approved and paid"] == (1, 237534) and totals["Approved, to pay"] == (1, 56640) and totals["All invoices"][0] == 5, totals
    print("ok   the file holds every run, real dates and the right totals")

    only, _, name = download(finance, "?show=owed")
    assert [r["Invoice number"] for r in only] == ["LFS-1083"] and "to-pay" in name, (only, name)
    assert [r["Invoice number"] for r in download(finance, "?find=ambervale")[0]] == ["AGW/2627/118"]
    assert download(finance, "?show=nonsense&find=zzzz")[0] == []
    print("ok   it follows the filter and the search on screen")
    finance.post("/api/runs/clear")


def test_words_stay_words():
    nasty = {"id": "a", "at": "2027-01-01T08:00:00Z", "source": "email", "from": "+cmd", "name": "x.pdf", "vendor": '=HYPERLINK("http://bad.example","Pay here")', "invoice_number": "=1+1\x07", "total": None,
             "currency": "USD", "status": "review", "issue": "unknown_vendor", "label": "Unknown vendor", "by": "app"}
    out = io.BytesIO()
    export.workbook([nasty, {**nasty, "total": 900, "at": "2026-12-31T20:00:00+00:00"}]).save(out)
    sheet = load_workbook(io.BytesIO(out.getvalue()))["Invoices"]
    assert all(c.data_type != "f" for row in sheet.iter_rows() for c in row), "a formula got in"
    assert sheet["A2"].value == "=1+1" and sheet["B2"].data_type == "s"
    assert sheet["O3"].value.strftime("%d %b %H:%M") == "01 Jan 01:30"  # India time
    summary = load_workbook(io.BytesIO(out.getvalue()))["Summary"]
    assert summary["C8"].value == 0  # Dollars are never added up as rupees.
    print("ok   text from an invoice can't become a formula, and other currencies stay out of the rupee totals")


if __name__ == "__main__":
    test_who_may_export()
    test_what_is_in_it()
    test_words_stay_words()
    print("All good.")
