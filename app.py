"""Invoice Desk: the web server.

Run it on a laptop:   pip install -r requirements.txt   then   python app.py
On Vercel the same file is found and started automatically.
"""
import json
import os
import re
import time
from datetime import timedelta
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_from_directory, session, stream_with_context
from werkzeug.exceptions import HTTPException

from desk import export, helper, importer, inbox, people, reader, records, warehouse
from desk.pipeline import after_a_count, answer, mark_paid, process, summary_of, undo_paid
from desk.records import Book
from desk.rules import PLAIN_RULES
from desk.store import History

HERE = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = int(4.4 * 1024 * 1024)
app.secret_key = people.secret()
app.config.update(SESSION_COOKIE_NAME="desk", SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")), PERMANENT_SESSION_LIFETIME=timedelta(days=7))
app.json.ensure_ascii = False
app.json.sort_keys = False
history = History()

SAMPLES = [
    {"id": "clean", "title": "Clean invoice", "about": "Everything matches its order.", "kind": "Normal case"},
    {"id": "short", "title": "Broken in transit", "about": "Fewer jars arrived than billed.", "kind": "Edge case"},
    {"id": "duplicate", "title": "Paid once already", "about": "An old bill with a new number.", "kind": "Edge case"},
    {"id": "split", "title": "One trip too many", "about": "Goes past its order.", "kind": "Edge case"},
    {"id": "bank", "title": "New bank account", "about": "The money would go elsewhere.", "kind": "Edge case"},
    {"id": "waiting", "title": "Not delivered yet", "about": "Nobody has counted it.", "kind": "Edge case"},
    {"id": "scan", "title": "Scan, no order number", "about": "A crooked photo.", "kind": "Edge case"},
    {"id": "monthly", "title": "Same amount, next month", "about": "Looks like a repeat, but isn't.", "kind": "Normal case"},
]
SAMPLE_IDS = {s["id"] for s in SAMPLES}


# ---- The door ------------------------------------------------------------------------------------
ANYONE = {"/api/state", "/api/login", "/api/logout", "/api/health", "/api/try-excel", "/api/try-ask"}
BOTH = {"/api/warehouse", "/api/ask"}


@app.before_request
def at_the_door():
    """Finance and the Warehouse each get their own part. This is checked here, so hiding a button isn't the only thing in the way."""
    path = request.path
    if not path.startswith("/api/") or path in ANYONE or path.startswith("/api/try/"):
        return None
    who = session.get("who")
    if not who:
        return jsonify(error="Log in first.", login=True), 401
    if path in BOTH or (who["role"] == "warehouse") == (path == "/api/warehouse/count"):
        return None
    return jsonify(error=people.WAREHOUSE_ONLY if who["role"] == "finance" else people.FINANCE_ONLY), 403


def signed():
    """How a person's name goes into the record of what happened."""
    who = session.get("who") or {"name": "A person", "title": ""}
    return f"{who['name']}, {who['title']}" if who["title"] else who["name"]


@app.post("/api/login")
def log_in():
    sent = request.get_json(silent=True) or {}
    try:
        session["who"] = people.log_in(str(sent.get("role", "")), sent.get("name"), sent.get("password"))
    except people.LoginProblem as problem:
        return jsonify(error=str(problem)), 400
    session.permanent = True
    return jsonify(me=session["who"])


@app.post("/api/logout")
def log_out():
    session.clear()
    return jsonify(ok=True)


@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(413)
def too_big(_):
    return jsonify(error="The file is over 4 MB. Save a smaller copy and try again."), 413


@app.errorhandler(Exception)
def anything_else(problem):
    if isinstance(problem, HTTPException):
        return (jsonify(error=problem.description), problem.code) if request.path.startswith("/api/") else problem
    app.logger.exception("unexpected problem")
    return jsonify(error="Something went wrong on the server. Try again."), 500


# ---- Pages and files -----------------------------------------------------------------------------
@app.get("/")
def home():
    return send_from_directory(HERE / "templates", "index.html", max_age=0)


@app.get("/samples/<name>.pdf")
def sample_file(name):
    if name not in SAMPLE_IDS:
        abort(404)
    return send_from_directory(HERE / "samples", f"{name}.pdf", mimetype="application/pdf", max_age=3600)


@app.get("/files/<name>.xlsx")
def excel_file(name):
    if name not in ("orchid-vale-records", "messy-orders-example"):
        abort(404)
    return send_from_directory(HERE / "samples" / "excel", f"{name}.xlsx", as_attachment=True, max_age=300)


@app.get("/<path:name>")
def public_file(name):
    """On Vercel these files come straight from its network. This is for running on a laptop."""
    return send_from_directory(HERE / "public", name)


# ---- What the screens need ---------------------------------------------------------------------------
@app.get("/api/state")
def state():
    return jsonify(company=records.COMPANY, samples=SAMPLES, rules=PLAIN_RULES, ai_ready=bool(reader.api_key()), ai_model=reader.model_label(reader.MODELS[0]),
                   history_lasting=history.lasting, inbox=inbox.connected(), inbox_address=inbox.address() if inbox.connected() else None, me=session.get("who"), logins=people.logins())


@app.get("/api/health")
def health():
    """Is everything connected? Add ?ai=1 to send the AI a one-word test, ?inbox=1 to look in the mailbox, and ?sheet=<link> to see if a Google Sheet can be read."""
    out = {"ai_key_found": bool(reader.api_key()), "models": reader.MODELS, "history": "database" if history.lasting else "temporary memory", "history_working": history.working(),
           "inbox": "connected" if inbox.connected() else "not connected", "records": Book.current(history).source.get("name"), "invoices_checked": len(history.summaries()),
           "deliveries_counted": len(warehouse.receipts(history))}
    if request.args.get("ai"):
        wanted = request.args["ai"]
        out["ai_test"] = reader.test_connection(wanted if wanted in reader.MODELS else None)
    if request.args.get("inbox"):
        problem = inbox.sync(history, force=True)
        out["inbox_test"] = {"ok": inbox.connected() and not problem, "message": problem or ("The mailbox opened." if inbox.connected() else "Add INBOX_EMAIL and INBOX_PASSWORD in Vercel, then deploy again."),
                             "waiting": len(inbox.listing(history)["waiting"])}
        if out["inbox_test"]["ok"]:
            try:
                out["inbox_test"]["mailbox"] = inbox.counts()
            except inbox.InboxProblem as why:
                out["inbox_test"]["mailbox"] = str(why)
    if request.args.get("sheet"):
        try:
            tabs, name = importer.read_google_sheet(request.args["sheet"])
            out["sheet_test"] = {"ok": True, "name": name, "tabs": [title for title, _ in tabs]}
        except importer.ImportProblem as problem:
            out["sheet_test"] = {"ok": False, "message": str(problem)}
    return jsonify(out)


# ---- Today: what the front page shows ------------------------------------------------------------------
def inbox_view(problem=None):
    return {"connected": inbox.connected(), "address": inbox.address() if inbox.connected() else None, "problem": problem, **inbox.listing(history)}


def records_brief(book):
    source = {k: v for k, v in book.source.items() if k != "columns"}
    return {"source": source, "updated_at": book.updated_at, "orders": len(book.orders), "vendors": len(book.vendors)}


@app.get("/api/today")
def today():
    runs, book = [r for r in history.summaries() if not r["again"]], Book.current(history)
    waiting = [r for r in runs if r["status"] == "review" and r["issue"] != "not_received"]
    counting = [r for r in runs if r["status"] == "review" and r["issue"] == "not_received"]
    owed = sorted((r for r in runs if r["status"] == "approved" and not r.get("paid_on")), key=lambda r: r.get("pay_by") or "9999")
    paid = [r for r in runs if r.get("paid_on")]
    total = lambda rows, key: round(sum(r.get(key) or 0 for r in rows if export.in_rupees(r)), 2)
    return jsonify(inbox=inbox_view((history.get_value("inbox") or {}).get("problem") if inbox.connected() else None), records=records_brief(book), checked=len(runs),
                   waiting={"count": len(waiting), "total": total(waiting, "total"), "rows": waiting[:3]}, counting={"count": len(counting), "total": total(counting, "total")},
                   owed={"count": len(owed), "total": total(owed, "paid"), "rows": owed[:3]}, paid={"count": len(paid), "total": total(paid, "paid")})


@app.get("/api/inbox")
def look_in_inbox():
    return jsonify(inbox_view(inbox.sync(history, force=bool(request.args.get("now")))))


def find_mail(item_id):
    item = history.item("mail", item_id) if re.fullmatch(r"\d{1,12}-\d", item_id) else None
    return item or abort(404, "This email isn't in the list any more.")


@app.get("/api/inbox/<item_id>/file")
def mail_file(item_id):
    item = find_mail(item_id)
    try:
        return Response(inbox.load_file(item, history), mimetype=item["mime"], headers={"Content-Security-Policy": "sandbox"})
    except inbox.InboxProblem as problem:
        return jsonify(error=str(problem)), 409


@app.post("/api/inbox/<item_id>/remove")
def remove_mail(item_id):
    inbox.update(find_mail(item_id), history, status="removed")
    return jsonify(inbox_view())


# ---- The warehouse ------------------------------------------------------------------------------------------
def warehouse_view():
    return warehouse.board(Book.current(history), warehouse.receipts(history), history.summaries())


@app.get("/api/warehouse")
def deliveries():
    return jsonify(warehouse_view())


@app.post("/api/warehouse/count")
def count_delivery():
    """The Warehouse saves a count. Every invoice that was waiting for it is checked again straight away."""
    sent = request.get_json(silent=True) or {}
    try:
        receipt = warehouse.record(sent, Book.current(history).order(sent.get("order")), session["who"]["name"], history)
    except warehouse.CountProblem as problem:
        return jsonify(error=str(problem)), 400
    changed = after_a_count(receipt, history)
    return jsonify(saved=receipt, changed=[{"invoice_number": c["invoice_number"], "approved": c["status"] == "approved"} for c in changed], **warehouse_view())


# ---- Records ---------------------------------------------------------------------------------------------
def records_view():
    book = Book.current(history)
    ledger, names = book.paid + history.ledger(), {v["id"]: v["name"] for v in book.vendors}
    counts = warehouse.receipts(history)
    orders = []
    for o in book.orders:
        billed = records.billed_on(o["id"], ledger)
        orders.append({**o, "vendor": names.get(o["vendor_id"], "Unknown vendor"), "value": records.order_value(o), "billed": sum(b["net"] for b in billed), "received": warehouse.received(o, counts),
                       "invoices": [{k: b.get(k) for k in ("invoice_number", "net", "invoice_date", "status")} for b in billed]})
    paid = [{**p, "vendor": names.get(p["vendor_id"], "Unknown vendor")} for p in ledger]
    vendors = [{**v, "bank": {**v.get("bank", {}), "account": "•••• " + v["bank"]["account"][-4:] if (v.get("bank") or {}).get("account") else None}} for v in book.vendors]
    return {**records_brief(book), "vendors": vendors, "orders": orders, "paid": sorted(paid, key=lambda p: p["settled_on"], reverse=True),
            "deliveries": warehouse_view()["done"], "rules": PLAIN_RULES}


@app.get("/api/records")
def company_records():
    return jsonify(records_view())


@app.errorhandler(importer.ImportProblem)
def import_problem(problem):
    return jsonify(error=str(problem)), 400


@app.post("/api/records/preview")
def preview_records():
    """Read a file or a Google Sheet and show what would change. Saves nothing yet."""
    upload = request.files.get("file")
    if upload:
        name = re.sub(r"[^\w .()\-]", "", Path(upload.filename or "records.xlsx").name)[:80] or "records.xlsx"
        return jsonify(importer.from_file(upload.read(), name, history))
    return jsonify(importer.from_sheet((request.get_json(silent=True) or {}).get("sheet"), history))


@app.post("/api/records/save")
def save_records():
    importer.confirm((request.get_json(silent=True) or {}).get("token"), history)
    return jsonify(records_view())


@app.post("/api/records/refresh")
def refresh_records():
    return jsonify(changes=importer.refresh(history), **records_view())


@app.post("/api/records/order")
def save_order():
    order = importer.typed_order(request.get_json(silent=True) or {}, history)
    return jsonify(saved=order["id"], **records_view())


@app.post("/api/records/restore")
def restore_records():
    importer.restore(history)
    return jsonify(records_view())


@app.get("/api/try-excel")
def try_excel():
    """Runs the column matching on the untidy example without saving. For checking the live site."""
    data = (HERE / "samples" / "excel" / "messy-orders-example.xlsx").read_bytes()
    plan = importer.prepare(importer.read_file(data, "messy-orders-example.xlsx"), {"kind": "file", "name": "messy-orders-example.xlsx"}, Book.demo())
    return jsonify(plan["report"])


# ---- The helper ----------------------------------------------------------------------------------------------
@app.post("/api/ask")
def ask_helper():
    sent = request.get_json(silent=True) or {}
    earlier = sent.get("earlier") if isinstance(sent.get("earlier"), list) else []
    return jsonify(helper.ask(sent.get("question"), earlier, session["who"]["role"], Book.current(history), history, inbox.address() if inbox.connected() else None))


@app.get("/api/try-ask")
def try_ask():
    """Shows how the AI understands a question, without looking anything up. For checking the live site."""
    started, question = time.time(), request.args.get("q", "What do we still have to pay?")[:300]
    got, by = helper.understand(question, [], Book.demo().vendors)
    return jsonify(question=question, understood=got, by=by, seconds=round(time.time() - started, 1))


# ---- Runs --------------------------------------------------------------------------------------------
def load_input():
    """One of the built-in samples, an emailed invoice, or an uploaded file."""
    mail_id, sample = request.form.get("mail"), request.form.get("sample")
    if mail_id:
        item = find_mail(mail_id)
        try:
            data = inbox.load_file(item, history)
        except inbox.InboxProblem as problem:
            raise reader.BadFile(str(problem))
        return data, reader.inspect_file(data), item["file"], "email", None, item
    if sample:
        if sample not in SAMPLE_IDS:
            raise reader.BadFile("There is no sample with that name.")
        data = (HERE / "samples" / f"{sample}.pdf").read_bytes()
        return data, reader.inspect_file(data), next(s["title"] for s in SAMPLES if s["id"] == sample), "sample", sample, None
    upload = request.files.get("file")
    if not upload:
        raise reader.BadFile("Choose an invoice first.")
    data = upload.read()
    name = re.sub(r"[^\w .()\-]", "", Path(upload.filename or "invoice").name)[:80] or "invoice"
    return data, reader.inspect_file(data), name, "upload", None, None


@app.post("/api/runs")
def start_run():
    try:
        data, info, name, source, sample, item = load_input()
    except reader.BadFile as problem:
        return jsonify(error=str(problem)), 400

    @stream_with_context
    def follow():
        try:
            for step in process(data, info, name, source, sample, history, mail={"item": item["id"], "name": item["name"]} if item else None):
                if step["event"] == "decision":
                    if item:
                        d = step["run"]["decision"]
                        inbox.update(item, history, status="checked", run_id=step["run"]["id"], result={"status": d["status"], "issue": d["issue"], "label": d["label"]})
                    step["run"] = with_reply(step["run"])
                yield json.dumps(step, ensure_ascii=False, separators=(",", ":")) + "\n"
        except Exception:
            app.logger.exception("run stopped")
            yield json.dumps({"event": "error", "error": "The check stopped halfway. Nothing was approved. Run it again."}) + "\n"

    return Response(follow(), mimetype="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


@app.get("/api/runs")
def list_runs():
    return jsonify(runs=history.summaries(), lasting=history.lasting)


@app.get("/api/runs/export")
def export_runs():
    """The dashboard's rows as an Excel file. It follows the filter and the search on screen."""
    data, name = export.as_file(history.summaries(), request.args.get("show", "all"), request.args.get("find", "")[:100])
    return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def with_reply(run):
    """Adds who the drafted email can go to. The sender's real address is never sent to the screen."""
    if run["decision"].get("email"):
        to, why_not = inbox.reply_plan(run, history)
        run = {**run, "reply": {"can": inbox.connected() and not why_not, "why": why_not or (None if inbox.connected() else "Connect the shared inbox to send emails from here."),
                                "to": inbox.hide(to) if run.get("mail") and to else run["decision"]["email"].get("to")}}
    return run


def find_run(run_id):
    run = history.get_run(run_id) if re.fullmatch(r"[0-9a-f]{6,24}", run_id) else None
    return run or abort(404, "This run isn't in the history any more.")


@app.get("/api/runs/<run_id>")
def one_run(run_id):
    return jsonify(with_reply(find_run(run_id)))


@app.get("/api/runs/<run_id>/file")
def run_file(run_id):
    import base64
    kept = history.get_file(run_id) if re.fullmatch(r"[0-9a-f]{6,24}", run_id) else None
    if not kept:
        abort(404, "The original file wasn't kept.")
    return Response(base64.b64decode(kept["data"]), mimetype=kept["mime"], headers={"Content-Security-Policy": "sandbox", "Content-Disposition": "inline"})


@app.post("/api/runs/<run_id>/answer")
def answer_run(run_id):
    sent = request.get_json(silent=True) or {}
    # Without a database this server may not remember the run, so the screen sends its own copy.
    kept = sent.get("run") if not history.lasting else None
    run = kept if isinstance(kept, dict) and kept.get("id") == run_id else find_run(run_id)
    try:
        return jsonify(with_reply(answer(run, str(sent.get("action", "")), history, signed())))
    except ValueError as problem:
        return jsonify(error=str(problem)), 409


@app.post("/api/runs/<run_id>/paid")
def pay_run(run_id):
    sent = request.get_json(silent=True) or {}
    kept = sent.get("run") if not history.lasting else None
    run = kept if isinstance(kept, dict) and kept.get("id") == run_id else find_run(run_id)
    try:
        return jsonify(with_reply(undo_paid(run, history, signed()) if sent.get("undo") else mark_paid(run, sent.get("paid_on"), sent.get("reference"), history, signed())))
    except ValueError as problem:
        return jsonify(error=str(problem)), 409


@app.post("/api/runs/<run_id>/send")
def send_email(run_id):
    run = find_run(run_id)
    try:
        inbox.send_reply(run, history, signed())
    except inbox.InboxProblem as problem:
        return jsonify(error=str(problem)), 409
    history.save_run(run, summary_of(run))
    return jsonify(with_reply(run))


@app.post("/api/runs/clear")
def clear_runs():
    """Start fresh: forget every past run and every delivery counted here, and put the emailed invoices back as new. The records stay as they are."""
    history.clear_runs()
    history.drop_value("receipts")
    inbox.reopen(history)
    return jsonify(ok=True)


@app.get("/api/try/<sample>")
def try_sample(sample):
    """Runs one sample without saving it. Handy for checking the live site before a demo. Add ?model= to try one AI model."""
    if sample not in SAMPLE_IDS:
        abort(404)
    data = (HERE / "samples" / f"{sample}.pdf").read_bytes()
    run, model = None, request.args.get("model")
    for step in process(data, reader.inspect_file(data), sample, "sample", sample, history, save=False, models=[model] if model in reader.MODELS else None):
        run = step.get("run", run) if step["event"] == "decision" else run
    return jsonify(decision={k: run["decision"][k] for k in ("status", "label", "headline", "reasons", "question")}, reading=run.get("reading"),
                   stages=[{k: s[k] for k in ("title", "status", "summary", "ms")} for s in run["stages"]], fields=run.get("fields"), seconds=run["seconds"])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"Invoice Desk is running at http://localhost:{port}")
    app.run(host="127.0.0.1", port=port, threaded=True)
