"""Invoice Desk: the web server.

Run it on a laptop:   pip install -r requirements.txt   then   python app.py
On Vercel the same file is found and started automatically.
"""
import json
import os
import re
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_from_directory, stream_with_context
from werkzeug.exceptions import HTTPException

from desk import reader, records
from desk.pipeline import answer, process
from desk.rules import PLAIN_RULES
from desk.store import History

HERE = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = int(4.4 * 1024 * 1024)
app.json.ensure_ascii = False
app.json.sort_keys = False
history = History()

SAMPLES = [
    {"id": "clean", "title": "Clean invoice", "about": "Matches its order. One price is slightly up, inside our limit.", "kind": "Normal case"},
    {"id": "duplicate", "title": "Paid once already", "about": "The same bill comes back with a new number and date.", "kind": "Edge case"},
    {"id": "split", "title": "One trip too many", "about": "Fine alone, but the third bill on this order goes past it.", "kind": "Edge case"},
    {"id": "bank", "title": "New bank account", "about": "Everything matches, except where the money should go.", "kind": "Edge case"},
    {"id": "scan", "title": "Scan, no order number", "about": "A crooked photo with tax inside the price.", "kind": "Edge case"},
    {"id": "monthly", "title": "Same amount, next month", "about": "Looks like a repeat, but it's a normal monthly bill.", "kind": "Normal case"},
]
SAMPLE_IDS = {s["id"] for s in SAMPLES}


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


@app.get("/<path:name>")
def public_file(name):
    """On Vercel these files come straight from its network. This is for running on a laptop."""
    return send_from_directory(HERE / "public", name)


# ---- What the screens need ---------------------------------------------------------------------------
@app.get("/api/state")
def state():
    return jsonify(company=records.COMPANY, samples=SAMPLES, rules=PLAIN_RULES,
                   ai_ready=bool(reader.api_key()), ai_model=reader.model_label(reader.MODELS[0]), history_lasting=history.lasting)


@app.get("/api/health")
def health():
    """Is everything connected? Add ?ai=1 to also send the AI a one-word test."""
    out = {"ai_key_found": bool(reader.api_key()), "models": reader.MODELS, "history": "database" if history.lasting else "temporary memory", "history_working": history.working()}
    if request.args.get("ai"):
        wanted = request.args["ai"]
        out["ai_test"] = reader.test_connection(wanted if wanted in reader.MODELS else None)
    return jsonify(out)


@app.get("/api/records")
def company_records():
    ledger = records.PAID + history.ledger()
    orders = []
    for o in records.ORDERS:
        billed = records.billed_on(o["id"], ledger)
        orders.append({**o, "vendor": records.vendor_by_id(o["vendor_id"])["name"], "value": records.order_value(o), "billed": sum(b["net"] for b in billed),
                       "invoices": [{k: b.get(k) for k in ("invoice_number", "net", "invoice_date", "status")} for b in billed]})
    paid = [{**p, "vendor": records.vendor_by_id(p["vendor_id"])["name"]} for p in ledger]
    vendors = [{**v, "bank": {**v["bank"], "account": "•••• " + v["bank"]["account"][-4:]}} for v in records.VENDORS]
    return jsonify(vendors=vendors, orders=orders, paid=sorted(paid, key=lambda p: p["settled_on"], reverse=True), rules=PLAIN_RULES)


# ---- Runs --------------------------------------------------------------------------------------------
def load_input():
    """Either one of the built-in samples or an uploaded file."""
    sample = request.form.get("sample")
    if sample:
        if sample not in SAMPLE_IDS:
            raise reader.BadFile("There is no sample with that name.")
        data = (HERE / "samples" / f"{sample}.pdf").read_bytes()
        return data, reader.inspect_file(data), next(s["title"] for s in SAMPLES if s["id"] == sample), "sample", sample
    upload = request.files.get("file")
    if not upload:
        raise reader.BadFile("Choose an invoice first.")
    data = upload.read()
    name = re.sub(r"[^\w .()\-]", "", Path(upload.filename or "invoice").name)[:80] or "invoice"
    return data, reader.inspect_file(data), name, "upload", None


@app.post("/api/runs")
def start_run():
    try:
        data, info, name, source, sample = load_input()
    except reader.BadFile as problem:
        return jsonify(error=str(problem)), 400

    @stream_with_context
    def follow():
        try:
            for step in process(data, info, name, source, sample, history):
                yield json.dumps(step, ensure_ascii=False, separators=(",", ":")) + "\n"
        except Exception:
            app.logger.exception("run stopped")
            yield json.dumps({"event": "error", "error": "The check stopped halfway. Nothing was approved. Run it again."}) + "\n"

    return Response(follow(), mimetype="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


@app.get("/api/runs")
def list_runs():
    return jsonify(runs=history.summaries(), lasting=history.lasting)


def find_run(run_id):
    run = history.get_run(run_id) if re.fullmatch(r"[0-9a-f]{6,24}", run_id) else None
    return run or abort(404, "This run isn't in the history any more.")


@app.get("/api/runs/<run_id>")
def one_run(run_id):
    return jsonify(find_run(run_id))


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
        return jsonify(answer(run, str(sent.get("action", "")), history))
    except ValueError as problem:
        return jsonify(error=str(problem)), 409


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
