"""The Export button on the dashboard: the rows on screen, as an Excel file."""
import io
from datetime import date, datetime, timedelta, timezone

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

INDIA = timezone(timedelta(hours=5, minutes=30))
SHOWS = {"all": "All", "review": "Needs review", "counting": "On hold", "owed": "To pay", "paid": "Paid", "rejected": "Rejected"}
# The same words and colours as on the dashboard.
DECISIONS = {"approved": ("Approved", "15694A"), "review": ("Needs review", "A35600"), "counting": ("On hold", "7A5015"), "rejected": ("Rejected", "B3261E")}
RUPEES = r'[>=10000000]##\,##\,##\,##0.00;[>=100000]##\,##\,##0.00;##,##0.00'  # 2,37,534.00
DAY, MOMENT = "d mmm yyyy", "d mmm yyyy, hh:mm"
COLUMNS = [("Invoice number", 21), ("Vendor", 32), ("Invoice date", 14), ("Order", 11), ("Invoice total", 16), ("Currency", 10), ("Decision", 14), ("Reason", 27),
           ("Amount to pay", 16), ("Pay by", 14), ("Paid on", 14), ("Payment reference", 20), ("Came from", 20), ("File", 24), ("Checked on (India time)", 24)]


def in_rupees(run):
    return (run.get("currency") or "INR") == "INR"


def decision_of(run):
    return "counting" if run["status"] == "review" and run.get("issue") == "not_received" else run["status"]


def pick(runs, show="all", words=""):
    """The same filters as the buttons and the search box on the dashboard."""
    tests = {"review": lambda r: decision_of(r) == "review", "counting": lambda r: decision_of(r) == "counting", "rejected": lambda r: r["status"] == "rejected",
             "owed": lambda r: r["status"] == "approved" and not r.get("paid_on"), "paid": lambda r: r["status"] == "approved" and r.get("paid_on")}
    rows = [r for r in runs if show not in tests or (tests[show](r) and not r.get("again"))]
    words = str(words or "").strip().lower()
    if words:
        rows = [r for r in rows if words in " ".join(str(r.get(k) or "") for k in ("vendor", "invoice_number", "name", "from")).lower()]
    return sorted(rows, key=lambda r: r.get("pay_by") or "9999") if show == "owed" else rows


def _day(text):
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


def _put(sheet, row, column, value, style=None, **look):
    """Writes one cell. Words from an invoice always stay words: a vendor called "=1+1" must not become a formula in someone's Excel."""
    cell = sheet.cell(row=row, column=column)
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
        cell.quotePrefix = value[:1] in ("=", "+", "-", "@")
    cell.font = Font(name="Arial", size=10, **look)
    if style:
        cell.number_format = style
    return cell


def _header(sheet, row, titles, numbers=()):
    for i, title in enumerate(titles, 1):
        cell = _put(sheet, row, i, title, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1C4A41")
        cell.alignment = Alignment(vertical="center", horizontal="right" if i in numbers else "left", indent=1 if i - 1 in numbers else 0)


def _reason(run):
    why = run["label"] if run["status"] != "approved" else "Every check passed" if run["by"] != "person" else "Part paid, by a person" if run["label"] == "Approved in part" else "Cleared by a person"
    return why + {"later": " (checked again later)", "before": " (checked before)"}.get(run.get("again"), "")


def workbook(rows, show="all", words="", now=None):
    now = (now or datetime.now(timezone.utc)).astimezone(INDIA)
    book = Workbook()
    sheet = book.active
    sheet.title = "Invoices"
    _header(sheet, 1, [title for title, _ in COLUMNS], numbers=(5, 9))
    sheet.row_dimensions[1].height = 24
    for i, (_, width) in enumerate(COLUMNS):
        sheet.column_dimensions[chr(65 + i)].width = width
    line = Border(bottom=Side(style="hair", color="B9C4C0"))
    for n, r in enumerate(rows, 2):
        word, colour = DECISIONS[decision_of(r)]
        came = {"sample": "Sample", "email": f"Email, {r.get('from') or 'unknown'}"}.get(r["source"], "Upload")
        checked = datetime.fromisoformat(r["at"].replace("Z", "+00:00")).astimezone(INDIA).replace(tzinfo=None)
        money = RUPEES if in_rupees(r) else "#,##0.00"
        _put(sheet, n, 1, r.get("invoice_number") or "No number")
        _put(sheet, n, 2, r.get("vendor") or "Unknown vendor")
        _put(sheet, n, 3, _day(r.get("invoice_date")), DAY)
        _put(sheet, n, 4, r.get("order"))
        _put(sheet, n, 5, r.get("total"), money)
        _put(sheet, n, 6, r.get("currency") or "INR")
        _put(sheet, n, 7, word, bold=True, color=colour)
        _put(sheet, n, 8, _reason(r))
        counts = r["status"] == "approved" and not r.get("again")  # An invoice that was checked twice is still paid once.
        _put(sheet, n, 9, r.get("paid") if counts else None, money)
        _put(sheet, n, 10, _day(r.get("pay_by")) if counts else None, DAY)
        _put(sheet, n, 11, _day(r.get("paid_on")), DAY)
        _put(sheet, n, 12, r.get("reference"))
        _put(sheet, n, 13, came)
        _put(sheet, n, 14, r.get("name"))
        _put(sheet, n, 15, checked, MOMENT)
        for i in range(1, len(COLUMNS) + 1):
            sheet.cell(row=n, column=i).border = line
            if i not in (5, 9):  # Everything but the two amounts starts on the left, a little away from the number before it.
                sheet.cell(row=n, column=i).alignment = Alignment(horizontal="left", indent=1 if i in (6, 10) else 0)
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = f"A1:{chr(64 + len(COLUMNS))}{len(rows) + 1}"
    sheet.page_setup.orientation, sheet.page_setup.fitToHeight, sheet.sheet_properties.pageSetUpPr.fitToPage = "landscape", 0, True
    _summary(book.create_sheet("Summary"), rows, show, words, now)
    return book


def _summary(sheet, rows, show, words, now):
    for column, width in (("A", 26), ("B", 12), ("C", 20)):
        sheet.column_dimensions[column].width = width
    _put(sheet, 1, 1, "Invoice Desk", bold=True).font = Font(name="Arial", size=14, bold=True, color="1C4A41")
    _put(sheet, 2, 1, f"Exported on {now.day} {now:%b %Y, %H:%M}, India time")
    _put(sheet, 3, 1, f"Rows: {SHOWS[show]}" + (f", matching \"{str(words).strip()}\"" if str(words or "").strip() else ""))
    _header(sheet, 5, ["Decision", "Invoices", "Amount (INR)"], numbers=(2, 3))
    add = lambda part, key: round(sum(r.get(key) or 0 for r in part if in_rupees(r)), 2)
    groups = [("Approved and paid", pick(rows, "paid"), "paid"), ("Approved, to pay", pick(rows, "owed"), "paid"), ("Needs review", pick(rows, "review"), "total"),
              ("On hold", pick(rows, "counting"), "total"), ("Rejected", pick(rows, "rejected"), "total")]
    for n, (name, part, key) in enumerate(groups, 6):
        _put(sheet, n, 1, name)
        _put(sheet, n, 2, len(part))
        _put(sheet, n, 3, add(part, key), RUPEES)
    _put(sheet, 11, 1, "All invoices", bold=True)
    _put(sheet, 11, 2, sum(not r.get("again") for r in rows), bold=True)
    for i in (1, 2, 3):
        sheet.cell(row=11, column=i).border = Border(top=Side(style="thin", color="1C4A41"))


def as_file(runs, show="all", words=""):
    """Returns the file and its name, such as invoice-desk-to-pay-2027-01-01.xlsx."""
    show = show if show in SHOWS else "all"
    out, now = io.BytesIO(), datetime.now(timezone.utc)
    workbook(pick(runs, show, words), show, words, now).save(out)
    part = "" if show == "all" else "-" + SHOWS[show].lower().replace(" ", "-")
    return out.getvalue(), f"invoice-desk{part}-{now.astimezone(INDIA):%Y-%m-%d}.xlsx"
