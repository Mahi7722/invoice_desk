"""The shared inbox: finds emailed invoices, and sends the reply when a person clicks Send.

It signs in with an app password kept in Vercel's settings. It only reads: nothing in the mailbox is
moved, deleted or marked. Senders' addresses never leave the server, because the demo site is public.
"""
import base64
import email
import imaplib
import os
import re
import smtplib
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from .records import COMPANY, now

WAIT_SECONDS = 20          # Look in the mailbox at most this often, however many people have the site open.
NEWEST = 30                # On the first look, only consider the latest emails.
BIGGEST_EMAIL = 14 * 1024 * 1024
BIGGEST_FILE = 4 * 1024 * 1024
KEEP_SMALL = 520_000       # Files up to this size are kept in the database, so they open quickly.
TYPES = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


class InboxProblem(Exception):
    """The mailbox can't be reached. The message says why."""


def _settings():
    address = os.environ.get("INBOX_EMAIL", "").strip()
    password = re.sub(r"\s", "", os.environ.get("INBOX_PASSWORD", ""))  # Google shows app passwords with spaces.
    return address, password


def connected():
    return all(_settings())


def address():
    return _settings()[0]


def _open():
    user, password = _settings()
    host = os.environ.get("INBOX_HOST", "imap.gmail.com")
    try:
        if os.environ.get("INBOX_TEST_PORT"):  # Tests on a laptop only.
            box = imaplib.IMAP4("127.0.0.1", int(os.environ["INBOX_TEST_PORT"]), timeout=10)
        else:
            box = imaplib.IMAP4_SSL(host, 993, timeout=12)
    except OSError:
        raise InboxProblem("The mail server didn't answer.")
    try:
        box.login(user, password)
        box.select("INBOX", readonly=True)
        return box
    except imaplib.IMAP4.error as why:
        said = str(why).lower()
        raise InboxProblem("Google didn't accept the app password. Check INBOX_EMAIL and INBOX_PASSWORD in Vercel." if "auth" in said or "credential" in said or "login" in said else "The mailbox couldn't be opened.")


def _attachments(message):
    """The invoices in one email: PDFs, and pictures big enough not to be a logo in a signature."""
    found = []
    for part in message.walk():
        kind, name = part.get_content_type(), part.get_filename() or ""
        if part.is_multipart():
            continue
        if kind not in TYPES and name.lower().endswith((".pdf", ".jpg", ".jpeg", ".png", ".webp")):
            kind = {"pdf": "application/pdf", "png": "image/png", "webp": "image/webp"}.get(name.lower().rsplit(".", 1)[-1], "image/jpeg")
        if kind not in TYPES:
            continue
        data = part.get_payload(decode=True) or b""
        if not data or len(data) > BIGGEST_FILE or (kind != "application/pdf" and len(data) < 40_000):
            continue
        name = re.sub(r"[^\w .()\-]", "", name)[:80] or f"invoice{TYPES[kind]}"
        found.append({"name": name, "mime": kind, "data": data})
    return found[:8]


def _items(uid, message):
    who, mail = parseaddr(str(message.get("From", "")))
    try:
        sent = parsedate_to_datetime(str(message.get("Date"))).astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        sent = now()
    for n, a in enumerate(_attachments(message)):
        yield {"id": f"{uid}-{n}", "uid": uid, "name": re.sub(r"\s+", " ", who).strip()[:60] or mail.split("@")[0][:40] or "Unknown sender", "email": mail[:120],
               "subject": re.sub(r"\s+", " ", str(message.get("Subject") or "No subject"))[:140], "message_id": str(message.get("Message-ID") or "")[:200].strip(),
               "file": a["name"], "mime": a["mime"], "size": len(a["data"]), "received_at": sent, "found_at": now(), "status": "waiting", "run_id": None, "result": None}, a["data"]


def sync(history, force=False):
    """Look for emails that arrived since last time. Returns a problem to show, or None."""
    if not connected():
        return None
    state = history.get_value("inbox") or {"last": 0, "box": None, "at": None, "problem": None}
    if state["at"] and (datetime.now(timezone.utc) - datetime.fromisoformat(state["at"])).total_seconds() < (4 if force else WAIT_SECONDS):
        return state["problem"]
    history.set_value("inbox", {**state, "at": now()})
    box = None
    try:
        box = _open()
        version = (box.response("UIDVALIDITY")[1] or [b""])[0]
        version = version.decode() if isinstance(version, bytes) else str(version)
        last = state["last"] if state["box"] == version else 0
        found = box.uid("SEARCH", None, f"UID {last + 1}:*")[1][0] or b""
        uids = sorted(int(u) for u in found.split() if int(u) > last)[-NEWEST:]
        fresh = {}
        for uid in uids[:12]:
            size = re.search(rb"RFC822\.SIZE (\d+)", b" ".join(x if isinstance(x, bytes) else x[0] for x in box.uid("FETCH", str(uid), "(RFC822.SIZE)")[1] if x))
            if size and int(size.group(1)) > BIGGEST_EMAIL:
                last = uid
                continue
            raw = next((x[1] for x in box.uid("FETCH", str(uid), "(BODY.PEEK[])")[1] if isinstance(x, tuple)), b"")
            for item, data in _items(uid, email.message_from_bytes(raw, policy=policy.default)):
                fresh[item["id"]] = item
                if len(data) <= KEEP_SMALL:
                    history.save_file("mail-" + item["id"], item["mime"], base64.b64encode(data).decode())
            last = uid
        history.put_items("mail", fresh)
        state = {"last": last, "box": version, "at": now(), "problem": None}
    except InboxProblem as why:
        state = {**state, "at": now(), "problem": str(why)}
    except (imaplib.IMAP4.error, OSError, ValueError) as why:
        print("inbox problem:", type(why).__name__, str(why)[:200])
        state = {**state, "at": now(), "problem": "The mailbox didn't answer properly. The app will try again."}
    finally:
        _close(box)
    history.set_value("inbox", state)
    return state["problem"]


def counts():
    """Only numbers: how many emails there are and how many carry a file. It shows why an email hasn't turned up."""
    box, out = _open(), {}
    try:
        places = {"inbox": "INBOX"}
        for line in box.list()[1] or []:
            text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
            for flag, label in (("\\Junk", "spam"), ("\\All", "all_mail")):
                if flag in text:
                    places[label] = text.rsplit(' "/" ', 1)[-1].strip()
        for label, name in places.items():
            answer, total = box.select(name, readonly=True)
            if answer == "OK":
                files = box.uid("SEARCH", None, "X-GM-RAW", '"has:attachment"')[1][0] or b""
                out[label] = {"emails": int(total[0]), "with_a_file": len(files.split())}
    except (imaplib.IMAP4.error, OSError, ValueError, TypeError) as why:
        out["stopped"] = type(why).__name__
    finally:
        _close(box)
    return out


def _close(box):
    try:
        if box:
            box.logout()
    except (imaplib.IMAP4.error, OSError):
        pass


def hide(mail):
    """maya@zamp.ai -> m•••@zamp.ai"""
    name, _, site = str(mail or "").partition("@")
    return f"{name[:1]}•••@{site}" if site else ""


def public(item):
    """What the screens may see. Never the sender's full address."""
    return {**{k: item.get(k) for k in ("id", "name", "subject", "file", "mime", "size", "received_at", "found_at", "status", "run_id", "result")}, "email": hide(item.get("email"))}


def listing(history):
    items = sorted(history.items("mail"), key=lambda i: i["received_at"], reverse=True)
    waiting = [public(i) for i in items if i["status"] == "waiting"]
    latest = {s["id"]: {"status": s["status"], "issue": s.get("issue"), "label": s["label"]} for s in history.summaries()} if len(items) > len(waiting) else {}
    done = [{**public(i), "result": latest.get(i["run_id"]) or i["result"]} for i in items if i["status"] == "checked"]  # An answer or a count may have changed it since.
    return {"waiting": waiting[:60], "checked": done[:8], "checked_count": len(done)}


def load_file(item, history):
    """The attachment itself, from the database or straight from the mailbox."""
    kept = history.get_file("mail-" + item["id"])
    if kept:
        return base64.b64decode(kept["data"])
    box = _open()
    try:
        raw = next((x[1] for x in box.uid("FETCH", str(item["uid"]), "(BODY.PEEK[])")[1] if isinstance(x, tuple)), b"")
    finally:
        _close(box)
    for other, data in _items(item["uid"], email.message_from_bytes(raw, policy=policy.default)):
        if other["id"] == item["id"]:
            return data
    raise InboxProblem("This email isn't in the mailbox any more.")


def update(item, history, **changes):
    item.update(changes)
    history.put_items("mail", {item["id"]: item})


def reopen(history):
    """Put every checked email back as new. Used by "Start fresh", so a demo can be repeated."""
    history.put_items("mail", {i["id"]: {**i, "status": "waiting", "run_id": None, "result": None, "found_at": now()} for i in history.items("mail") if i["status"] == "checked"})


# ---- Replies --------------------------------------------------------------------------------------------
def reply_plan(run, history):
    """Who the reply may go to. Returns (address, reason it can't be sent)."""
    letter = run["decision"].get("email")
    if not letter:
        return None, "There's no email to send."
    item = history.item("mail", run["mail"]["item"]) if run.get("mail") else None
    on_file = letter.get("to")
    if run["decision"].get("issue") == "bank_account" or not item:
        # A changed bank account may mean the sender is the fraudster, so never answer the sender.
        if not on_file:
            return None, "We have no address on file for this vendor."
        if on_file.endswith(".example"):
            return None, f"We'd only write to the address on file, {on_file}. It's made up for this demo, so nothing is sent."
        return on_file, None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", item["email"]) or re.match(r"(no-?reply|mailer-daemon|postmaster)", item["email"], re.I):
        return None, "This sender can't receive replies."
    return item["email"], None


def send_reply(run, history, who="A person"):
    if not connected():
        raise InboxProblem("Connect the shared inbox first.")
    to, why_not = reply_plan(run, history)
    if why_not:
        raise InboxProblem(why_not)
    letter, sent = run["decision"]["email"], run.setdefault("sent", [])
    if any(s["subject"] == letter["subject"] for s in sent):
        raise InboxProblem("This email was already sent.")
    if len(sent) >= 3:
        raise InboxProblem("Enough emails were sent about this invoice.")
    user, password = _settings()
    message = EmailMessage()
    message["From"] = f"{COMPANY['short_name']} payables <{user}>"
    message["To"], message["Subject"] = to, letter["subject"]
    item = history.item("mail", run["mail"]["item"]) if run.get("mail") else None
    if item and item.get("message_id") and to == item["email"]:
        message["In-Reply-To"] = message["References"] = item["message_id"]
    message.set_content(letter["body"] + "\n\n--\nSent by Invoice Desk, a student demo project. The company and its records are made up.")
    try:
        if os.environ.get("SMTP_TEST_PORT"):
            server = smtplib.SMTP("127.0.0.1", int(os.environ["SMTP_TEST_PORT"]), timeout=10)
        else:
            server = smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), 465, timeout=15)
            server.login(user, password)
        with server:
            server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise InboxProblem("Google didn't accept the app password. Check INBOX_PASSWORD in Vercel.")
    except (smtplib.SMTPException, OSError):
        raise InboxProblem("The email couldn't be sent. Try again in a minute.")
    sent.append({"at": now(), "to": hide(to), "subject": letter["subject"]})
    run["audit"].append({"at": now(), "who": who, "what": f"Sent the email to {hide(to)}"})
    return run
