"""Builds the eight sample invoices, their thumbnails and their saved readings.

Every vendor lays out its invoice differently, as real vendors do. The Astra bill is
turned into a slightly crooked, noisy picture, so it has no text inside the file.

Needs reportlab, pillow and numpy, plus pdftoppm. The live app does not need any of them.
Run from the project folder:  python tools/make_samples.py
"""
import io
import json
import math
import random
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples"
THUMBS = ROOT / "public" / "thumbs"
W, H = A4
sys.path.insert(0, str(ROOT))
from desk.text import irn_for  # noqa: E402  The same rule the app checks with.

OURS = "27AAOCO0000V1ZZ"
IRN = {
    "clean": irn_for("27ABPCB0000K1ZV", date(2026, 12, 18), "BPP/26-27/0482"),
    "duplicate": irn_for("27AAGFL0000D1Z5", date(2026, 11, 30), "LFS-1062"),  # Still the code of the first invoice. That's the giveaway.
    "monthly": irn_for("27AAGFL0000D1Z5", date(2026, 12, 30), "LFS-1083"),
    "split": irn_for("27ACSFS0000M1ZZ", date(2026, 12, 20), "SCL/1247"),
    "bank": irn_for("24AATFT0000Q1ZZ", date(2026, 12, 21), "TIS-0904"),
    "short": irn_for("09AAJCA0000T1ZK", date(2026, 12, 23), "AGW/2627/118"),
}


def find(name):
    hits = subprocess.run(["fc-list", ":", "file"], capture_output=True, text=True).stdout.split("\n")
    for line in hits:
        path = line.strip().rstrip(":")
        if path.endswith("/" + name):
            return path
    raise SystemExit(f"Font not found: {name}")


for alias, file in {
    "Pop": "Poppins-Regular.ttf", "Pop-M": "Poppins-Medium.ttf", "Pop-B": "Poppins-Bold.ttf",
    "Lib": "LiberationSans-Regular.ttf", "Lib-B": "LiberationSans-Bold.ttf",
    "Cal": "Caladea-Regular.ttf", "Cal-B": "Caladea-Bold.ttf", "Cal-I": "Caladea-Italic.ttf",
    "Carl": "Carlito-Regular.ttf", "Carl-B": "Carlito-Bold.ttf",
    "Mono": "AnonymousPro-Regular.ttf", "Mono-B": "AnonymousPro-Bold.ttf",
    "Arc": "ArchivoBlack-Regular.ttf",
}.items():
    pdfmetrics.registerFont(TTFont(alias, find(file)))


def money(n, paise=True):
    """1234567.5 -> 12,34,567.50 (Indian grouping)."""
    whole, frac = f"{n:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    s = ",".join(groups + [tail]) if groups else tail
    return f"{s}.{frac}" if paise else s


class Page:
    def __init__(self, path, title, author):
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle(title)
        self.c.setAuthor(author)

    def text(self, x, y, s, font="Lib", size=9, color="#1c1c1c", align="l"):
        c = self.c
        c.setFont(font, size)
        c.setFillColor(HexColor(color))
        yy = H - y
        if align == "r":
            c.drawRightString(x, yy, s)
        elif align == "c":
            c.drawCentredString(x, yy, s)
        else:
            c.drawString(x, yy, s)

    def rule(self, x1, y1, x2, y2, color="#999999", w=0.6):
        self.c.setStrokeColor(HexColor(color))
        self.c.setLineWidth(w)
        self.c.line(x1, H - y1, x2, H - y2)

    def box(self, x, y, w, h, fill=None, stroke=None, lw=0.6):
        if fill:
            self.c.setFillColor(HexColor(fill))
        if stroke:
            self.c.setStrokeColor(HexColor(stroke))
            self.c.setLineWidth(lw)
        self.c.rect(x, H - y - h, w, h, fill=1 if fill else 0, stroke=1 if stroke else 0)

    def qr(self, x, y, size, seller, number, day, total, irn):
        """The code an e-invoice carries. It holds the main details and the IRN."""
        code = QrCodeWidget(json.dumps({"SellerGstin": seller, "BuyerGstin": OURS, "DocNo": number, "DocDt": day, "TotInvVal": total, "Irn": irn}), barLevel="L", barBorder=0)
        x1, y1, x2, y2 = code.getBounds()
        art = Drawing(size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0])
        art.add(code)
        renderPDF.draw(art, self.c, x, H - y - size)

    def signature(self, x, y, scale=1.0, color="#1b2f7a", seed=1):
        """A made-up squiggle, drawn as one pen stroke."""
        rnd, c = random.Random(seed), self.c
        c.saveState()
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(1.25)
        c.setLineCap(1)
        pen = c.beginPath()
        px, py = x, H - y
        pen.moveTo(px, py)
        for i in range(7):
            rise = (17 if i in (0, 3) else 8) * scale * (0.8 + 0.5 * rnd.random())
            step = 10.5 * scale * (0.75 + 0.6 * rnd.random())
            pen.curveTo(px + step * 0.1, py + rise, px + step * 0.75, py + rise * 0.9, px + step * 0.8, py - 3 * scale * rnd.random())
            px, py = px + step * 0.8, py - 1.5 * scale * rnd.random()
        pen.curveTo(px + 9 * scale, py + 5 * scale, px + 20 * scale, py + 2 * scale, px + 30 * scale, py + 6 * scale)
        c.drawPath(pen, stroke=1, fill=0)
        c.restoreState()

    def seal(self, x, y, r, words, middle, color="#3b3f9c"):
        """A vendor's round rubber stamp."""
        c = self.c
        c.saveState()
        c.translate(x, H - y)
        c.setStrokeColor(HexColor(color))
        c.setFillColor(HexColor(color))
        for radius, width in ((r, 1.6), (r * 0.66, 0.8)):
            c.setLineWidth(width)
            c.circle(0, 0, radius, stroke=1, fill=0)
        c.setFont("Lib-B", r * 0.235)
        step = 300 / max(1, len(words) - 1)
        for i, letter in enumerate(words):
            c.saveState()
            c.rotate(150 - i * step)
            c.drawCentredString(0, r * 0.75, letter)
            c.restoreState()
        c.setFont("Lib-B", r * 0.3)
        c.drawCentredString(0, -r * 0.1, middle)
        c.restoreState()

    def save(self):
        self.c.showPage()
        self.c.save()


BUYER = ["Orchid Vale Foods Pvt Ltd", "Plot 14, Chakan Industrial Area", "Pune 410501, Maharashtra", f"GSTIN {OURS}"]


# 1. Clean invoice -----------------------------------------------------------------------------
def bluepeak(path):
    p, ink, blue = Page(path, "Invoice BPP/26-27/0482", "Bluepeak Packaging"), "#22303c", "#1467a8"
    c = p.c
    c.setFillColor(HexColor(blue))
    mark = c.beginPath()
    for i, (x, y) in enumerate([(44, 84), (62, 50), (70, 64), (77, 54), (94, 84)]):
        (mark.moveTo if i == 0 else mark.lineTo)(x, H - y)
    mark.close()
    c.drawPath(mark, fill=1, stroke=0)
    p.text(104, 66, "Bluepeak Packaging Pvt Ltd", "Pop-B", 15, ink)
    p.text(104, 81, "Gat 221, Talegaon MIDC, Pune 410507   accounts@bluepeak.example   +91 20 5550 0142", "Pop", 7.4, "#5b6b78")
    p.text(551, 128, "Tax invoice", "Pop-M", 20, blue, "r")

    y = 128
    for label, val in [("Invoice no.", "BPP/26-27/0482"), ("Invoice date", "18 Dec 2026"), ("Your order", "PO-7001"), ("Due date", "17 Jan 2027")]:
        p.text(44, y, label, "Pop", 8, "#5b6b78")
        p.text(118, y, val, "Pop-M", 9, ink)
        y += 15

    p.text(44, 210, "Bill to", "Pop", 8, "#5b6b78")
    for i, line in enumerate(BUYER):
        p.text(44, 224 + i * 12.5, line, "Pop-M" if i == 0 else "Pop", 9, ink)
    p.text(330, 210, "Seller tax number", "Pop", 8, "#5b6b78")
    p.text(330, 224, "GSTIN 27ABPCB0000K1ZV", "Pop", 9, ink)
    p.text(330, 243, "Deliver to", "Pop", 8, "#5b6b78")
    p.text(330, 257, "Plot 14, Chakan Industrial Area, Pune 410501", "Pop", 9, ink)

    top = 290
    p.box(44, top, 507, 22, fill="#e8f1f8")
    cols = [(52, "Description", "l"), (284, "HSN", "l"), (398, "Qty", "r"), (470, "Rate (INR)", "r"), (543, "Amount (INR)", "r")]
    for x, t, a in cols:
        p.text(x, top + 14.5, t, "Pop-M", 8, blue, a)
    rows = [("5-ply corrugated carton, 12 x 10 x 8 in", "48191010", "4,000 pcs", 42.0, 168000.0),
            ("Printed label roll, 1000 labels", "48211020", "60 rolls", 555.0, 33300.0)]
    y = top + 42
    for d, hsn, q, r, a in rows:
        p.text(52, y, d, "Pop", 9, ink)
        p.text(284, y, hsn, "Pop", 9, ink)
        p.text(398, y, q, "Pop", 9, ink, "r")
        p.text(470, y, money(r), "Pop", 9, ink, "r")
        p.text(543, y, money(a), "Pop", 9, ink, "r")
        p.rule(44, y + 9, 551, y + 9, "#d5dee5", 0.5)
        y += 28
    y += 6
    for label, val, strong in [("Subtotal", 201300.0, 0), ("CGST 9%", 18117.0, 0), ("SGST 9%", 18117.0, 0), ("Total payable", 237534.0, 1)]:
        if strong:
            p.box(330, y - 13, 221, 24, fill=blue)
        p.text(340, y + (3 if strong else 0), label, "Pop-M" if strong else "Pop", 10 if strong else 9, "#ffffff" if strong else "#5b6b78")
        p.text(543, y + (3 if strong else 0), ("INR " if strong else "") + money(val), "Pop-B" if strong else "Pop", 11 if strong else 9, "#ffffff" if strong else ink, "r")
        y += 18 if not strong else 0
    p.text(44, y + 34, "Rupees two lakh thirty-seven thousand five hundred thirty-four only", "Pop", 8.4, "#5b6b78")

    p.text(44, 560, "Pay to", "Pop", 8, "#5b6b78")
    for i, (a, b) in enumerate([("Bank", "Deccan Union Bank"), ("Account no.", "4471 0082 1930"), ("IFSC", "DCUB0001042")]):
        p.text(44, 576 + i * 14, a, "Pop", 8.6, "#5b6b78")
        p.text(118, 576 + i * 14, b, "Pop-M", 9, ink)
    p.text(44, 640, "Payment terms: 30 days from invoice date.", "Pop", 8.4, "#5b6b78")
    p.signature(446, 694, 1.0, "#1b2f7a", 5)
    p.rule(400, 700, 551, 700, "#9fb0bd", 0.6)
    p.text(551, 713, "For Bluepeak Packaging Pvt Ltd", "Pop", 8, "#5b6b78", "r")
    p.qr(44, 716, 74, "27ABPCB0000K1ZV", "BPP/26-27/0482", "18/12/2026", 237534, IRN["clean"])
    p.text(130, 748, "IRN", "Pop-M", 8, ink)
    p.text(130, 761, IRN["clean"], "Lib", 7.4, ink)
    p.text(130, 774, "Registered on the e-invoice portal, 18 Dec 2026", "Pop", 7.4, "#5b6b78")
    p.save()


# 2 and 6. Cleaning invoices, one a disguised repeat, one a normal monthly bill -----------------
def lumen(path, number, date, period, due, irn, day):
    p, ink, green = Page(path, f"Invoice {number}", "Lumen Facility Services LLP"), "#2a2a26", "#4c6b2f"
    p.text(W / 2, 72, "Lumen Facility Services LLP", "Cal-B", 21, green, "c")
    p.text(W / 2, 90, "Office 9, Baner Link Road, Pune 411045   |   invoices@lumenfs.example   |   GSTIN 27AAGFL0000D1Z5", "Cal", 8.6, "#66665c", "c")
    p.rule(60, 104, W - 60, 104, green, 1.2)
    p.rule(60, 107, W - 60, 107, green, 0.4)
    p.text(60, 142, "INVOICE", "Cal-B", 14, ink)
    p.text(W - 60, 142, date, "Cal", 11, ink, "r")
    p.text(60, 160, "Number:", "Cal", 11, "#66665c")
    p.text(108, 160, number, "Cal-B", 11, ink)
    p.text(60, 200, "To", "Cal-I", 11, "#66665c")
    for i, line in enumerate(BUYER):
        p.text(60, 217 + i * 15, line, "Cal-B" if i == 0 else "Cal", 11, ink)
    for i, (a, b) in enumerate([("Purchase order:", "PO-7004"), ("Service period:", period), ("Site:", "Plot 14, Chakan Industrial Area, Pune 410501")]):
        p.text(60, 296 + i * 17, a, "Cal", 11, "#66665c")
        p.text(146, 296 + i * 17, b, "Cal-B", 11, ink)

    p.rule(60, 348, W - 60, 348, ink, 0.8)
    p.text(60, 364, "Particulars", "Cal-B", 11, ink)
    p.text(378, 364, "Qty", "Cal-B", 11, ink, "r")
    p.text(455, 364, "Rate", "Cal-B", 11, ink, "r")
    p.text(W - 60, 364, "Amount", "Cal-B", 11, ink, "r")
    p.rule(60, 373, W - 60, 373, ink, 0.4)
    p.text(60, 394, "Monthly deep cleaning, Chakan plant", "Cal", 11, ink)
    p.text(60, 409, "Production floor, cold rooms and loading bay", "Cal-I", 9.6, "#66665c")
    p.text(378, 394, "1 month", "Cal", 11, ink, "r")
    p.text(455, 394, "48,000.00", "Cal", 11, ink, "r")
    p.text(W - 60, 394, "48,000.00", "Cal", 11, ink, "r")
    p.rule(60, 428, W - 60, 428, "#b9b9ad", 0.5)
    for i, (a, b, bold) in enumerate([("Subtotal", "48,000.00", 0), ("GST at 18%", "8,640.00", 0), ("Total due", "Rs. 56,640.00", 1)]):
        p.text(455, 448 + i * 19, a, "Cal-B" if bold else "Cal", 11.5 if bold else 11, ink, "r")
        p.text(W - 60, 448 + i * 19, b, "Cal-B" if bold else "Cal", 11.5 if bold else 11, ink, "r")
    p.rule(400, 497, W - 60, 497, green, 1.2)
    p.text(60, 556, f"Please pay by {due} to:", "Cal", 11, ink)
    p.text(60, 574, "Konkan Mercantile Bank, account 2290 3348 0127, IFSC KMBX0000317", "Cal-B", 11, ink)
    p.text(60, 640, "Thank you for your business.", "Cal-I", 11, "#66665c")
    p.signature(62, 682, 1.05, "#23306b", 11)
    p.text(60, 700, "Joseph Pinto", "Cal", 11, ink)
    p.text(60, 714, "Partner", "Cal-I", 10, "#66665c")
    p.qr(W - 60 - 76, 628, 76, "27AAGFL0000D1Z5", number, day, 56640, irn)
    p.rule(60, 742, W - 60, 742, "#b9b9ad", 0.5)
    p.text(60, 757, "E-invoice reference number (IRN)", "Cal", 9, "#66665c")
    p.text(60, 770, irn, "Lib", 8.2, ink)
    p.save()


# 3. Third invoice on one order ------------------------------------------------------------------
def sundar(path):
    p, navy, ink = Page(path, "Invoice SCL/1247", "Sundar Cold Logistics"), "#13315c", "#1d2733"
    p.box(0, 0, W, 78, fill=navy)
    p.text(40, 40, "SUNDAR COLD LOGISTICS", "Carl-B", 20, "#ffffff")
    p.text(40, 57, "Shed 6, Market Yard, Pune 411037    billing@sundarcold.example    +91 20 5550 0178", "Carl", 9.4, "#c8d6ea")
    p.text(W - 40, 40, "FREIGHT INVOICE", "Carl-B", 13, "#ffffff", "r")
    p.text(W - 40, 57, "GSTIN 27ACSFS0000M1ZZ", "Carl", 9.4, "#c8d6ea", "r")

    p.box(40, 98, 250, 84, stroke="#9fb0c8")
    p.text(50, 114, "Bill to", "Carl-B", 9.6, navy)
    for i, line in enumerate(BUYER):
        p.text(50, 129 + i * 13, line, "Carl-B" if i == 0 else "Carl", 10, ink)
    p.box(305, 98, 250, 84, stroke="#9fb0c8")
    for i, (a, b) in enumerate([("Invoice no.", "SCL/1247"), ("Date", "20-12-2026"), ("PO ref.", "PO-7002"), ("Period", "December 2026"), ("Terms", "Net 20 days")]):
        p.text(315, 115 + i * 14.4, a, "Carl", 10, "#5a6b80")
        p.text(385, 115 + i * 14.4, b, "Carl-B", 10.4, ink)

    top = 204
    p.box(40, top, 515, 20, fill="#dfe7f2")
    for x, t, a in [(48, "Trip date", "l"), (116, "Description", "l"), (330, "Vehicle", "l"), (440, "Qty", "r"), (492, "Rate", "r"), (547, "Amount", "r")]:
        p.text(x, top + 13.5, t, "Carl-B", 9.8, navy, a)
    trips = [("02 Dec", "LR 88213", "MH14 GT 4471"), ("07 Dec", "LR 88240", "MH14 GT 4471"), ("12 Dec", "LR 88276", "MH12 QX 9038"), ("17 Dec", "LR 88301", "MH14 GT 4471")]
    y = top + 36
    for d, lr, v in trips:
        p.text(48, y, d, "Carl", 10, ink)
        p.text(116, y, f"Refrigerated truck, Pune to Goa ({lr})", "Carl", 10, ink)
        p.text(330, y, v, "Carl", 10, ink)
        p.text(440, y, "1 trip", "Carl", 10, ink, "r")
        p.text(492, y, "38,000", "Carl", 10, ink, "r")
        p.text(547, y, "38,000.00", "Carl", 10, ink, "r")
        p.rule(40, y + 8, 555, y + 8, "#cdd7e4", 0.5)
        y += 24
    y += 8
    for a, b, bold in [("Freight, 4 trips", "1,52,000.00", 0), ("CGST 6%", "9,120.00", 0), ("SGST 6%", "9,120.00", 0), ("Amount payable (INR)", "1,70,240.00", 1)]:
        p.text(470, y, a, "Carl-B" if bold else "Carl", 11.4 if bold else 10, navy if bold else ink, "r")
        p.text(547, y, b, "Carl-B" if bold else "Carl", 11.4 if bold else 10, navy if bold else ink, "r")
        y += 17
    p.rule(340, y - 28, 555, y - 28, navy, 0.9)

    p.box(40, 470, 515, 58, stroke="#9fb0c8")
    p.text(50, 487, "Bank details", "Carl-B", 10, navy)
    p.text(50, 503, "Konkan Mercantile Bank    A/c 2290 1175 6604    IFSC KMBX0000317", "Carl", 10.4, ink)
    p.text(50, 518, "Temperature logs for all trips are available on request.", "Carl", 9.4, "#5a6b80")
    p.signature(468, 582, 0.95, "#13315c", 23)
    p.text(W - 40, 600, "Authorised signatory", "Carl", 9.6, "#5a6b80", "r")
    p.rule(430, 588, 555, 588, "#9fb0c8", 0.6)
    p.qr(40, 552, 74, "27ACSFS0000M1ZZ", "SCL/1247", "20/12/2026", 170240, IRN["split"])
    p.text(126, 566, "IRN", "Carl-B", 9.6, navy)
    p.text(126, 580, IRN["split"][:32], "Carl", 9.6, ink)
    p.text(126, 593, IRN["split"][32:], "Carl", 9.6, ink)
    p.save()


# 4. Changed bank account --------------------------------------------------------------------------
def trivane(path):
    p, red, ink = Page(path, "Invoice TIS-0904", "Trivane Industrial Supplies"), "#b3261e", "#191919"
    p.box(40, 40, 10, 46, fill=red)
    p.text(60, 60, "TRIVANE", "Arc", 24, ink)
    p.text(60, 78, "INDUSTRIAL SUPPLIES", "Lib-B", 10.4, red)
    for i, line in enumerate(["Unit 3, Naroda GIDC, Ahmedabad 382330", "accounts@trivane.example  |  +91 79 5550 0163", "GSTIN 24AATFT0000Q1ZZ"]):
        p.text(W - 40, 52 + i * 12.5, line, "Lib", 8.4, "#555555", "r")
    p.box(40, 104, 515, 24, fill=ink)
    p.text(50, 120, "TAX INVOICE", "Lib-B", 11, "#ffffff")
    p.text(W - 50, 120, "No. TIS-0904", "Lib-B", 11, "#ffffff", "r")

    p.text(40, 152, "Customer", "Lib-B", 8.6, red)
    for i, line in enumerate(BUYER):
        p.text(40, 166 + i * 12.6, line, "Lib-B" if i == 0 else "Lib", 9.2, ink)
    for i, (a, b) in enumerate([("Date", "21/12/2026"), ("Order no.", "PO-7003"), ("Dispatch", "By road, 19/12/2026"), ("Terms", "30 days"), ("Ship to", "Plot 14, Chakan, Pune 410501")]):
        p.text(360, 152 + i * 14, a, "Lib", 9, "#555555")
        p.text(415, 152 + i * 14, b, "Lib-B", 9.2, ink)

    top = 232
    p.box(40, top, 515, 20, fill="#efefef", stroke="#bcbcbc")
    for x, t, a in [(48, "#", "l"), (68, "Item", "l"), (362, "Qty", "r"), (452, "Unit price", "r"), (547, "Amount", "r")]:
        p.text(x, top + 13.4, t, "Lib-B", 8.8, ink, a)
    y = top + 36
    for n, d, q, r, a in [("1", "Conveyor motor, 2 HP", "2 nos", 64500.0, 129000.0), ("2", "Bearing set 6205", "10 sets", 1850.0, 18500.0)]:
        p.text(48, y, n, "Lib", 9.2, ink)
        p.text(68, y, d, "Lib", 9.2, ink)
        p.text(362, y, q, "Lib", 9.2, ink, "r")
        p.text(452, y, money(r), "Lib", 9.2, ink, "r")
        p.text(547, y, money(a), "Lib", 9.2, ink, "r")
        p.rule(40, y + 9, 555, y + 9, "#cfcfcf", 0.5)
        y += 26
    y += 4
    for a, b, bold in [("Taxable value", "1,47,500.00", 0), ("IGST 18%", "26,550.00", 0), ("Grand total (INR)", "1,74,050.00", 1)]:
        p.text(452, y, a, "Lib-B" if bold else "Lib", 10.6 if bold else 9.2, ink, "r")
        p.text(547, y, b, "Lib-B" if bold else "Lib", 10.6 if bold else 9.2, ink, "r")
        y += 17

    p.box(40, 432, 515, 104, fill="#fdf1f0", stroke=red, lw=1.2)
    p.text(52, 452, "IMPORTANT: OUR BANK ACCOUNT HAS CHANGED", "Lib-B", 10.4, red)
    p.text(52, 468, "Please update your records and pay this invoice to the new account below. Kindly treat as urgent.", "Lib", 9, ink)
    for i, (a, b) in enumerate([("Bank", "Harbour City Bank"), ("Account no.", "7781 2043 5519"), ("IFSC", "HCBK0000458")]):
        p.text(52, 490 + i * 14, a, "Lib", 9.2, "#555555")
        p.text(126, 490 + i * 14, b, "Lib-B", 9.6, ink)
    p.qr(40, 560, 76, "24AATFT0000Q1ZZ", "TIS-0904", "21/12/2026", 174050, IRN["bank"])
    p.text(128, 574, "IRN", "Lib-B", 8.6, red)
    p.text(128, 587, IRN["bank"], "Lib", 7.4, ink)
    p.signature(430, 640, 1.0, "#191919", 31)
    p.rule(420, 646, 555, 646, "#999999", 0.6)
    p.text(555, 658, "For Trivane Industrial Supplies", "Lib", 8.4, "#555555", "r")
    p.text(40, 700, "Goods once sold will not be taken back. Warranty as per manufacturer.", "Lib", 7.8, "#777777")
    p.save()


# 5 and 8. A small printer's bill book: one scanned with no order number, one sent before the goods arrived --
SCAN_FIELDS = {}


def bill_book(c, number, day, ref, item, more, amount, words):
    """One page of Astra's bill book. Remembers where each detail sits, because a scan has no text to search."""
    p = Page.__new__(Page)
    p.c = c
    ink, press = "#23262b", "#1f3a6e"

    def field(name, x, y, s, font="Mono-B", size=13, color=ink, align="l"):
        p.text(x, y, s, font, size, color, align)
        w = pdfmetrics.stringWidth(s, font, size)
        left = x - w if align == "r" else x
        SCAN_FIELDS[name] = (left - 4, y - size, left + w + 4, y + 5)

    p.box(38, 40, W - 76, H - 150, stroke=press, lw=1.6)
    field("vendor_name", 188, 82, "ASTRA PRINT WORKS", "Arc", 20, press)
    p.text(W / 2, 100, "Offset and screen printers, 14 Shukrawar Peth, Pune 411002", "Lib", 9.4, press, "c")
    p.text(W / 2, 114, "Mob. +91 20 5550 0185   astraprints@mail.example", "Lib", 9.4, press, "c")
    field("vendor_gstin", 212, 130, "GSTIN 27AFWPA0000C1Z7", "Lib-B", 9.8, press)
    p.rule(38, 142, W - 38, 142, press, 1)
    p.text(52, 166, "Bill No.", "Lib", 11, press)
    field("invoice_number", 104, 166, number, "Mono-B", 15, "#b02a2a")
    p.text(400, 166, "Date", "Lib", 11, press)
    field("invoice_date", 434, 166, day)
    p.rule(100, 171, 230, 171, press, 0.4)
    p.rule(430, 171, 540, 171, press, 0.4)
    p.text(52, 194, "M/s.", "Lib", 11, press)
    p.text(88, 194, "Orchid Vale Foods Pvt Ltd", "Mono-B", 13, ink)
    p.rule(84, 199, 540, 199, press, 0.4)
    field("delivery_address", 88, 217, "Plot 14, Chakan Ind. Area, Pune 410501", "Mono-B", 12.4)
    p.rule(84, 222, 540, 222, press, 0.4)
    p.text(52, 240, "GSTIN", "Lib", 11, press)
    field("bill_to_gstin", 92, 240, OURS, "Mono-B", 12.4)
    p.rule(88, 245, 230, 245, press, 0.4)
    p.text(240, 240, "Ref.", "Lib", 11, press)
    p.text(268, 240, ref, "Mono-B", 11, ink)
    p.rule(264, 245, 540, 245, press, 0.4)

    p.rule(38, 258, W - 38, 258, press, 1)
    p.rule(38, 281, W - 38, 281, press, 1)
    for x in (76, 350, 438):
        p.rule(x, 258, x, 560, press, 0.7)
    for x, t in [(57, "No."), (213, "Particulars"), (394, "Qty"), (497, "Amount (Rs.)")]:
        p.text(x, 273, t, "Lib-B", 10, press, "c")
    p.text(52, 307, "1", "Mono-B", 13, ink)
    field("lines", 86, 307, item)
    p.text(86, 325, more, "Mono-B", 13, ink)
    p.text(426, 307, "10,000", "Mono-B", 13, ink, "r")
    p.text(545, 307, amount, "Mono-B", 13, ink, "r")
    p.text(86, 372, "(rate incl. of GST 18%)", "Mono", 12.5, ink)
    p.rule(38, 560, W - 38, 560, press, 1)
    p.rule(38, 590, W - 38, 590, press, 1)
    p.text(340, 580, "TOTAL", "Lib-B", 12, press, "r")
    field("total", 545, 580, amount, "Mono-B", 15, ink, "r")
    p.text(52, 614, words, "Mono", 12, ink)
    p.text(52, 646, "Bank: Deccan Union Bank", "Lib", 10.4, press)
    p.text(52, 661, "A/c", "Lib", 10.4, press)
    field("bank_account", 72, 661, "447102553016", "Lib-B", 10.6, press)
    p.text(158, 661, "IFSC DCUB0001042", "Lib", 10.4, press)
    p.seal(420, 672, 40, "ASTRA PRINT WORKS", "PUNE")
    p.signature(446, 694, 1.15, "#17171c", 41)
    p.text(540, 716, "For Astra Print Works", "Lib", 10, press, "r")
    SCAN_FIELDS["signature"] = (378, 630, 544, 720)


def boxes_of(turn=lambda x, y: (x, y)):
    """Where each detail is, as 0-1000 boxes: [top, left, bottom, right]."""
    boxes = []
    for name, (x1, y1, x2, y2) in SCAN_FIELDS.items():
        pts = [turn(x, y) for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        boxes.append({"field": name, "page": 1, "box": [round(min(ys) / H * 1000), round(min(xs) / W * 1000), round(max(ys) / H * 1000), round(max(xs) / W * 1000)]})
    return boxes


def astra_early(path):
    """Billed before the goods reached us, so the warehouse has nothing to show yet."""
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("Bill APW-324")
    bill_book(c, "APW-324", "29/12/2026", "Your PO-7006", "Regular sleeves printing,", "2 col., with die cutting", "69,620.00", "Rs. Sixty nine thousand six hundred twenty only")
    c.showPage()
    c.save()
    return [b for b in boxes_of() if b["field"] == "signature"]


def astra(path):
    tmp = io.BytesIO()
    c = canvas.Canvas(tmp, pagesize=A4)
    bill_book(c, "APW-319", "19/12/2026", "your festive sleeves order, Nov 2026", "Festive sleeves printing,", "4 col., with die cutting", "76,700.00", "Rs. Seventy six thousand seven hundred only")
    c.showPage()
    c.save()

    # Print it, then "scan" it: paper tint, uneven light, a crease, speckle, blur, a tilt and an office stamp.
    pdf = ROOT / "samples" / "_astra.pdf"
    pdf.write_bytes(tmp.getvalue())
    dpi = 160
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", str(pdf), str(pdf.with_suffix(""))], check=True)
    img = Image.open(pdf.with_suffix(".png")).convert("RGB")
    pdf.unlink()
    pdf.with_suffix(".png").unlink()

    stamp = Image.new("RGBA", (470, 190), (0, 0, 0, 0))
    d = ImageDraw.Draw(stamp)
    f1, f2 = ImageFont.truetype(find("ArchivoBlack-Regular.ttf"), 52), ImageFont.truetype(find("LiberationSans-Bold.ttf"), 34)
    violet = (82, 60, 150, 205)
    d.rounded_rectangle([6, 6, 463, 183], 14, outline=violet, width=6)
    d.text((235, 62), "RECEIVED", font=f1, fill=violet, anchor="mm")
    d.text((235, 132), "23 DEC 2026", font=f2, fill=violet, anchor="mm")
    grain = np.array(stamp).astype(float)
    rng = np.random.default_rng(7)
    grain[..., 3] *= np.clip(rng.normal(0.86, 0.22, grain.shape[:2]), 0.15, 1)
    stamp = Image.fromarray(grain.astype("uint8"), "RGBA").rotate(9, expand=True, resample=Image.BICUBIC)
    img = img.convert("RGBA")
    img.alpha_composite(stamp, (int(img.width * 0.55), int(img.height * 0.40)))
    img = img.convert("RGB")

    a = np.array(img).astype(float) / 255
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    light = 0.985 - 0.10 * (xx / w) ** 2 - 0.07 * (1 - yy / h) ** 2
    crease = 1 - 0.09 * np.exp(-((yy - h * 0.485) / 3.2) ** 2) + 0.02 * np.exp(-((yy - h * 0.489) / 5) ** 2)
    paper = np.array([0.965, 0.955, 0.925])
    a = a * paper * (light * crease)[..., None] + rng.normal(0, 0.022, (h, w, 1))
    img = Image.fromarray((np.clip(a, 0, 1) * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.75))
    angle = 1.3
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=(196, 194, 188))
    jpg = io.BytesIO()
    img.save(jpg, "JPEG", quality=72)
    out = canvas.Canvas(str(path), pagesize=A4)
    out.setTitle("Scan_20261223_1107")
    out.drawImage(ImageReader(io.BytesIO(jpg.getvalue())), 0, 0, W, H)
    out.showPage()
    out.save()

    # Where each field ended up after the tilt, as 0-1000 boxes: [top, left, bottom, right].
    th = math.radians(angle)

    def turn(x, y):
        dx, dy = x - W / 2, y - H / 2
        return W / 2 + dx * math.cos(th) + dy * math.sin(th), H / 2 - dx * math.sin(th) + dy * math.cos(th)

    return boxes_of(turn)


# 7. Broken in transit --------------------------------------------------------------------------------
def ambervale(path):
    p, amber, ink, soft = Page(path, "Invoice AGW/2627/118", "Ambervale Glassworks"), "#7a3d08", "#1f1a15", "#6d6358"
    p.box(0, 0, 176, H, fill=amber)
    c = p.c
    c.setStrokeColor(HexColor("#f3c98b"))
    c.setLineWidth(2)
    c.roundRect(28, H - 112, 36, 58, 7, stroke=1, fill=0)  # A jar with a lid.
    c.line(26, H - 50, 66, H - 50)
    c.line(28, H - 84, 64, H - 84)
    p.text(28, 146, "Ambervale", "Pop-B", 19, "#ffffff")
    p.text(28, 164, "Glassworks Pvt Ltd", "Pop-M", 11.5, "#f3dcbc")
    for i, line in enumerate(["Shed 40, Kiln Road", "Firozabad 283203", "Uttar Pradesh", "", "billing@ambervale.example", "+91 5612 555 0147", "", "GSTIN", "09AAJCA0000T1ZK"]):
        p.text(28, 200 + i * 14, line, "Pop", 8.4, "#f3dcbc")
    p.box(20, 682, 112, 112, fill="#ffffff")
    p.qr(28, 690, 96, "09AAJCA0000T1ZK", "AGW/2627/118", "23/12/2026", 109150, IRN["short"])

    x = 206
    p.text(x, 78, "Tax invoice", "Pop-B", 24, amber)
    for i, (a, b) in enumerate([("Invoice no.", "AGW/2627/118"), ("Date", "23 Dec 2026"), ("Your order", "PO-7007"), ("Due", "22 Jan 2027")]):
        p.text(x + (i % 2) * 174, 110 + (i // 2) * 32, a, "Pop", 8, soft)
        p.text(x + (i % 2) * 174, 123 + (i // 2) * 32, b, "Pop-M", 10, ink)
    p.text(x, 190, "Sold to", "Pop", 8, soft)
    for i, line in enumerate(BUYER):
        p.text(x, 204 + i * 13, line, "Pop-M" if i == 0 else "Pop", 9, ink)
    p.text(x + 200, 190, "Delivered to", "Pop", 8, soft)
    for i, line in enumerate(["Stores, Plot 14", "Chakan Industrial Area", "Pune 410501"]):
        p.text(x + 200, 204 + i * 13, line, "Pop", 9, ink)

    p.rule(x, 276, 560, 276, amber, 1.4)
    for at, t, side in [(x, "Item", "l"), (430, "Quantity", "r"), (486, "Rate", "r"), (560, "Amount", "r")]:
        p.text(at, 292, t, "Pop-M", 8.4, amber, side)
    p.rule(x, 300, 560, 300, "#d9cbbb", 0.6)
    p.text(x, 322, "Glass jar with lid, 350 ml", "Pop-M", 10, ink)
    p.text(x, 336, "HSN 70109000, packed 24 to a carton", "Pop", 8, soft)
    for at, t in [(430, "5,000 pcs"), (486, "18.50"), (560, "92,500.00")]:
        p.text(at, 322, t, "Pop", 10, ink, "r")
    p.rule(x, 350, 560, 350, "#d9cbbb", 0.6)
    for i, (a, b, bold) in enumerate([("Taxable value", "92,500.00", 0), ("IGST 18%", "16,650.00", 0), ("Total (INR)", "1,09,150.00", 1)]):
        p.text(486, 374 + i * 20, a, "Pop-B" if bold else "Pop", 11 if bold else 9.4, amber if bold else soft, "r")
        p.text(560, 374 + i * 20, b, "Pop-B" if bold else "Pop", 11 if bold else 9.4, amber if bold else ink, "r")
    p.text(x, 476, "Pay to", "Pop", 8, soft)
    p.text(x, 490, "Deccan Union Bank, account 4471 0336 1185, IFSC DCUB0003076", "Pop-M", 9, ink)
    p.text(x, 520, "Sent by road on 22 Dec 2026, lorry receipt 55180. Handle with care.", "Pop", 8.4, soft)
    p.signature(452, 628, 1.0, "#1b2f7a", 53)
    p.rule(420, 634, 560, 634, "#c9b9a6", 0.6)
    p.text(560, 647, "Authorised signatory", "Pop", 8, soft, "r")
    p.text(x, 706, "IRN", "Pop-M", 8.4, amber)
    p.text(x, 720, IRN["short"], "Lib", 7.8, ink)
    p.text(x, 734, "Registered on the e-invoice portal on 23 Dec 2026", "Pop", 7.6, soft)
    p.save()


def thumb(name):
    pdf = OUT / f"{name}.pdf"
    stem = THUMBS / name
    subprocess.run(["pdftoppm", "-r", "110", "-png", "-singlefile", str(pdf), str(stem)], check=True)
    im = Image.open(stem.with_suffix(".png")).convert("RGB")
    im = im.resize((560, round(560 * im.height / im.width)), Image.LANCZOS)
    im.save(stem.with_suffix(".webp"), "WEBP", quality=82)
    stem.with_suffix(".png").unlink()


def reading(**kw):
    base = {"document_type": "invoice", "vendor_name": None, "vendor_gstin": None, "bill_to_name": "Orchid Vale Foods Pvt Ltd", "bill_to_gstin": OURS,
            "delivery_address": "Plot 14, Chakan Industrial Area, Pune 410501",
            "invoice_number": None, "invoice_date": None, "due_date": None, "po_number": None, "order_reference": None,
            "service_period": None, "currency": "INR", "lines": [], "subtotal": None, "tax_amount": None, "tax_rate": None,
            "tax_included": False, "total": None, "bank_name": None, "bank_account": None, "bank_ifsc": None, "irn": None, "signature": "signature", "notes": None,
            "legibility": "clear", "unsure_fields": [], "regions": []}
    base.update(kw)
    return base


def main():
    random.seed(4)
    OUT.mkdir(exist_ok=True)
    THUMBS.mkdir(parents=True, exist_ok=True)
    bluepeak(OUT / "clean.pdf")
    lumen(OUT / "duplicate.pdf", "LFS-1062-A", "22 December 2026", "November 2026", "21 January 2027", IRN["duplicate"], "22/12/2026")
    sundar(OUT / "split.pdf")
    trivane(OUT / "bank.pdf")
    boxes = astra(OUT / "scan.pdf")
    lumen(OUT / "monthly.pdf", "LFS-1083", "30 December 2026", "December 2026", "29 January 2027", IRN["monthly"], "30/12/2026")
    ambervale(OUT / "short.pdf")
    signed_at = astra_early(OUT / "waiting.pdf")
    for name in ("clean", "duplicate", "split", "bank", "scan", "monthly", "short", "waiting"):
        thumb(name)

    trip = lambda lr: {"description": f"Refrigerated truck, Pune to Goa ({lr})", "quantity": 1, "unit": "trip", "unit_price": 38000, "amount": 38000}
    clean_line = {"description": "Monthly deep cleaning, Chakan plant", "quantity": 1, "unit": "month", "unit_price": 48000, "amount": 48000}
    cleaning = dict(vendor_name="Lumen Facility Services LLP", vendor_gstin="27AAGFL0000D1Z5", po_number="PO-7004", lines=[clean_line],
                    subtotal=48000, tax_amount=8640, tax_rate=18, total=56640, bank_name="Konkan Mercantile Bank", bank_account="229033480127", bank_ifsc="KMBX0000317")
    seen = lambda *box: [{"field": "signature", "page": 1, "box": [round(box[0] / H * 1000), round(box[1] / W * 1000), round(box[2] / H * 1000), round(box[3] / W * 1000)]}]
    readings = {
        "clean": reading(vendor_name="Bluepeak Packaging Pvt Ltd", vendor_gstin="27ABPCB0000K1ZV", invoice_number="BPP/26-27/0482",
                         invoice_date="2026-12-18", due_date="2027-01-17", po_number="PO-7001",
                         lines=[{"description": "5-ply corrugated carton, 12 x 10 x 8 in", "quantity": 4000, "unit": "pcs", "unit_price": 42, "amount": 168000},
                                {"description": "Printed label roll, 1000 labels", "quantity": 60, "unit": "rolls", "unit_price": 555, "amount": 33300}],
                         subtotal=201300, tax_amount=36234, tax_rate=18, total=237534,
                         bank_name="Deccan Union Bank", bank_account="447100821930", bank_ifsc="DCUB0001042", irn=IRN["clean"], regions=seen(670, 440, 716, 551)),
        "duplicate": reading(invoice_number="LFS-1062-A", invoice_date="2026-12-22", due_date="2027-01-21", service_period="November 2026", irn=IRN["duplicate"], regions=seen(658, 58, 717, 150), **cleaning),
        "monthly": reading(invoice_number="LFS-1083", invoice_date="2026-12-30", due_date="2027-01-29", service_period="December 2026", irn=IRN["monthly"], regions=seen(658, 58, 717, 150), **cleaning),
        "split": reading(vendor_name="Sundar Cold Logistics", vendor_gstin="27ACSFS0000M1ZZ", invoice_number="SCL/1247", invoice_date="2026-12-20",
                         po_number="PO-7002", service_period="December 2026", lines=[trip(x) for x in ("LR 88213", "LR 88240", "LR 88276", "LR 88301")],
                         subtotal=152000, tax_amount=18240, tax_rate=12, total=170240,
                         bank_name="Konkan Mercantile Bank", bank_account="229011756604", bank_ifsc="KMBX0000317", irn=IRN["split"], regions=seen(560, 430, 604, 555)),
        "bank": reading(vendor_name="Trivane Industrial Supplies", vendor_gstin="24AATFT0000Q1ZZ", invoice_number="TIS-0904", invoice_date="2026-12-21",
                        po_number="PO-7003",
                        lines=[{"description": "Conveyor motor, 2 HP", "quantity": 2, "unit": "nos", "unit_price": 64500, "amount": 129000},
                               {"description": "Bearing set 6205", "quantity": 10, "unit": "sets", "unit_price": 1850, "amount": 18500}],
                        subtotal=147500, tax_amount=26550, tax_rate=18, total=174050,
                        bank_name="Harbour City Bank", bank_account="778120435519", bank_ifsc="HCBK0000458", irn=IRN["bank"], regions=seen(615, 420, 662, 555),
                        delivery_address="Plot 14, Chakan, Pune 410501",
                        notes="IMPORTANT: OUR BANK ACCOUNT HAS CHANGED. Please update your records and pay this invoice to the new account below. Kindly treat as urgent."),
        "short": reading(vendor_name="Ambervale Glassworks Pvt Ltd", vendor_gstin="09AAJCA0000T1ZK", invoice_number="AGW/2627/118", invoice_date="2026-12-23", due_date="2027-01-22",
                         po_number="PO-7007", delivery_address="Stores, Plot 14, Chakan Industrial Area, Pune 410501",
                         lines=[{"description": "Glass jar with lid, 350 ml", "quantity": 5000, "unit": "pcs", "unit_price": 18.5, "amount": 92500}],
                         subtotal=92500, tax_amount=16650, tax_rate=18, total=109150,
                         bank_name="Deccan Union Bank", bank_account="447103361185", bank_ifsc="DCUB0003076", irn=IRN["short"], regions=seen(606, 420, 650, 560)),
        "waiting": reading(vendor_name="Astra Print Works", vendor_gstin="27AFWPA0000C1Z7", invoice_number="APW-324", invoice_date="2026-12-29", po_number="PO-7006",
                           delivery_address="Plot 14, Chakan Ind. Area, Pune 410501",
                           lines=[{"description": "Regular sleeves printing, 2 col., with die cutting", "quantity": 10000, "unit": "pcs", "unit_price": None, "amount": 69620}],
                           tax_rate=18, tax_included=True, total=69620, signature="both",
                           bank_name="Deccan Union Bank", bank_account="447102553016", bank_ifsc="DCUB0001042", regions=signed_at),
        "scan": reading(vendor_name="Astra Print Works", vendor_gstin="27AFWPA0000C1Z7", invoice_number="APW-319", invoice_date="2026-12-19",
                        delivery_address="Plot 14, Chakan Ind. Area, Pune 410501", signature="both",
                        order_reference="your festive sleeves order, Nov 2026",
                        lines=[{"description": "Festive sleeves printing, 4 col., with die cutting", "quantity": 10000, "unit": "pcs", "unit_price": None, "amount": 76700}],
                        tax_rate=18, tax_included=True, total=76700,
                        bank_name="Deccan Union Bank", bank_account="447102553016", bank_ifsc="DCUB0001042",
                        legibility="partly_unclear", regions=boxes),
    }
    (OUT / "readings.json").write_text(json.dumps(readings, indent=1))
    print("Built", ", ".join(sorted(readings)))


if __name__ == "__main__":
    main()
