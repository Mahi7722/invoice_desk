"""Builds the two Excel files that come with the demo.

  orchid-vale-records.xlsx     the demo records, ready to put in Google Sheets and connect
  messy-orders-example.xlsx    an untidy export, to show the column matching

Needs openpyxl.  Run from the project folder:  python tools/make_excel.py
"""
import json
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "excel"
load = lambda name: json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))
VENDORS, ORDERS, PAID = load("vendors.json"), load("purchase_orders.json"), load("paid_invoices.json")
NAME = {v["id"]: v["name"] for v in VENDORS}
PLAIN, BOLD = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
HEAD, FILL = Font(name="Arial", size=10, bold=True, color="FFFFFF"), PatternFill("solid", fgColor="17233B")
LINE = Border(bottom=Side(style="thin", color="D2DCD8"))
day = lambda text: date.fromisoformat(text) if text else None


def table(ws, headings, rows, widths, formats=None):
    ws.append(headings)
    for row in rows:
        ws.append(row)
    for c in ws[1]:
        c.font, c.fill, c.alignment = HEAD, FILL, Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24
    for r in ws.iter_rows(min_row=2):
        for c in r:
            c.font, c.border, c.alignment = PLAIN, LINE, Alignment(vertical="top", wrap_text=isinstance(c.value, str) and len(c.value) > 30)
            if isinstance(c.value, date):
                c.number_format = "dd mmm yyyy"
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for letter, fmt in (formats or {}).items():
        for c in ws[letter][1:]:
            c.number_format = fmt
    ws.freeze_panes = "A2"


def records():
    wb = Workbook()
    ws = wb.active
    ws.title = "Purchase orders"
    rows, n = [], 2
    for o in ORDERS:
        for l in o["lines"]:
            rows.append([o["id"], NAME[o["vendor_id"]], l["item"], l["quantity"], l["unit"], l["unit_price"], f"=D{n}*F{n}", day(o["raised"]), o["status"], o["kind"], o["title"]])
            n += 1
    table(ws, ["Order number", "Vendor", "Item", "Quantity", "Unit", "Unit price (INR)", "Line value (INR)", "Order date", "Status", "Goods or service", "Title"], rows,
          [14, 30, 42, 11, 9, 16, 16, 14, 10, 12, 42], {"D": "#,##0", "F": "#,##0.00", "G": "#,##0.00"})
    table(wb.create_sheet("Vendors"), ["Vendor", "GST number", "Needs an IRN", "Bank", "Bank account", "IFSC", "Contact", "Phone", "Email", "Status", "Why blocked", "Supplies", "Approved since"],
          [[v["name"], v["gstin"], "yes" if v["e_invoice"] else "no", v["bank"]["name"], v["bank"]["account"], v["bank"]["ifsc"], v["contact"], v["phone"], v["email"], v["status"], v.get("blocked_reason"), v["supplies"], day(v["since"])] for v in VENDORS],
          [30, 20, 11, 26, 18, 15, 18, 20, 30, 11, 36, 24, 15])
    table(wb.create_sheet("Paid invoices"), ["Invoice number", "Vendor", "Order number", "Invoice date", "Service month", "Quantity", "Before tax (INR)", "Total paid (INR)", "Paid on"],
          [[p["invoice_number"], NAME[p["vendor_id"]], p["po_id"], day(p["invoice_date"]), p["service_period"], p["quantity"], p["net"], p["total"], day(p["settled_on"])] for p in PAID],
          [18, 30, 14, 14, 18, 11, 17, 17, 14], {"F": "#,##0", "G": "#,##0.00", "H": "#,##0.00"})
    ws = wb.create_sheet("How to use")
    notes = ["How to use this sheet", "Edit any row in the first three tabs, then click Refresh in Invoice Desk. The app will match this sheet.",
             "Use one row per item. Repeat the order number when an order has more than one item.", "Status is open or closed for orders, and approved or blocked for vendors.",
             "Goods are counted by the warehouse before an invoice is paid. Services, such as trucking and cleaning, are not.",
             "Needs an IRN is yes for vendors with a yearly turnover above 5 crore rupees. Their invoices must carry the government's e-invoice code.",
             "Line value works itself out from quantity and unit price.", "To try it: change the quantity of PO-7002 from 12 to 13, refresh, and check the sample \"One trip too many\" again.",
             "Every company, person and bank account here is made up."]
    for i, text in enumerate(notes, 1):
        ws.cell(i, 1, text).font = Font(name="Arial", size=13, bold=True) if i == 1 else PLAIN
        ws.cell(i, 1).alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 100
    wb.save(OUT / "orchid-vale-records.xlsx")


def messy():
    wb = Workbook()
    ws = wb.active
    ws.title = "PO REG DEC"
    ws["A1"], ws["A2"] = "ORCHID VALE FOODS PVT LTD", "PO register as on 30-12-2026 (exported)"
    ws["A1"].font, ws["A2"].font = Font(name="Arial", size=12, bold=True), PLAIN
    head = ["Sr", "Supp. Name", "PO Dt.", "Doc No.", "Mat. Desc", "UoM", "Ord Qty", "Rate/Unit", "Value", "Rmks"]
    rows = [
        [1, "BLUEPEAK PACKAGING", "28-12-2026", 7008, "Stretch wrap film, 500 mm", "Rolls", 120, 310, None, ""],
        [2, "Trivane Industrial Supp.", "28-12-2026", 7009, "Timing belt HTD 5M", "Nos", 6, 2250, None, "urgent"],
        ["", "", "", "", "Idler pulley 40 mm", "Nos", 12, 640, None, ""],
        [3, "Sundar Cold Logistics", "29-12-2026", 7010, "Reefer truck, Pune to Hyderabad", "Trips", 8, 46500, None, "Jan plan"],
        [4, "Astra Print Works", "26-11-2026", 7006, "Regular carton sleeve, 2-colour print", "Pcs", 12000, 5.9, None, "qty revised"],
        [5, "Lumen Facility Services", "30-12-2026", 7011, "Pest control, quarterly visit", "Nos", "TBC", 9500, None, "qty pending"],
        [6, "Zenith Tools", "30-12-2026", 7012, "Torque wrench set", "Set", 2, 8800, None, "new supplier"],
    ]
    for i, h in enumerate(head, 1):
        c = ws.cell(4, i, h)
        c.font, c.fill = BOLD, PatternFill("solid", fgColor="D9D9D9")
    for n, row in enumerate(rows, 5):
        for i, value in enumerate(row, 1):
            ws.cell(n, i, value if value != "" else None).font = PLAIN
        ws.cell(n, 9, f'=IFERROR(G{n}*H{n},0)').font = PLAIN
        ws.cell(n, 9).number_format = "#,##0"
    last = 4 + len(rows)
    ws.cell(last + 1, 2, "TOTAL").font = BOLD
    ws.cell(last + 1, 9, f"=SUM(I5:I{last})").font = BOLD
    ws.cell(last + 1, 9).number_format = "#,##0"
    for i, w in enumerate([5, 27, 12, 9, 38, 8, 10, 11, 12, 15], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    wb.save(OUT / "messy-orders-example.xlsx")


if __name__ == "__main__":
    records()
    messy()
    print("Built", ", ".join(p.name for p in sorted(OUT.glob("*.xlsx"))))
