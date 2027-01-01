"""Where past runs are kept: Upstash Redis when it is connected, otherwise this server's memory."""
import json
import os
import re
import threading

import requests

PREFIX = "invoicedesk:"
READING_LIFE = 60 * 60 * 24 * 30
FILE_LIMIT = 700_000


def _setting(*names):
    for name in names:
        if os.environ.get(name):
            return os.environ[name].strip()
    for key, value in os.environ.items():  # Vercel can add its own prefix, such as STORAGE_KV_REST_API_URL.
        if value and any(key.endswith("_" + name) for name in names):
            return value.strip()
    return ""


class MemoryBox:
    """A stand-in for the database, good enough for a laptop. Forgets everything on restart."""
    lasting = False

    def __init__(self):
        self.values, self.tables, self.lock = {}, {}, threading.Lock()

    def run(self, *commands):
        out = []
        with self.lock:
            for cmd in commands:
                op, key, rest = cmd[0], cmd[1], cmd[2:]
                if op == "SET":
                    self.values[key] = rest[0]
                    out.append("OK")
                elif op == "GET":
                    out.append(self.values.get(key))
                elif op == "HSET":
                    self.tables.setdefault(key, {})[rest[0]] = rest[1]
                    out.append(1)
                elif op == "HGET":
                    out.append(self.tables.get(key, {}).get(rest[0]))
                elif op == "DEL":
                    out.append(int(self.values.pop(key, None) is not None or self.tables.pop(key, None) is not None))
                elif op == "HVALS":
                    out.append(list(self.tables.get(key, {}).values()))
                elif op == "PING":
                    out.append("PONG")
        return out


class UpstashBox:
    lasting = True

    def __init__(self, url, token):
        self.url, self.session = url.rstrip("/"), requests.Session()
        self.session.headers["Authorization"] = f"Bearer {token}"

    def run(self, *commands):
        for patience in (4, 8):  # A server that was asleep can hold a dead connection. Then try again on a new one. Doing any of these twice is harmless.
            try:
                r = self.session.post(f"{self.url}/pipeline", json=[list(c) for c in commands], timeout=(3, patience))
                break
            except (requests.ConnectionError, requests.Timeout):
                self.session.close()
                if patience == 8:
                    raise
        r.raise_for_status()
        answers = r.json()
        for a in answers:
            if a.get("error"):
                raise RuntimeError(a["error"])
        return [a.get("result") for a in answers]


def count_once(rows):
    """One invoice can be checked several times, but its money must be counted once. So one check counts, and the others get a note.
    The one that counts is the paid one, or else one approved from an email or an upload, or else the latest."""
    weight = lambda r: 2 if r.get("paid_on") else int(r["status"] == "approved" and r.get("source") != "sample")
    best, keys = {}, []
    for r in rows:  # Newest first.
        number = re.sub(r"[^A-Z0-9]", "", str(r.get("invoice_number") or "").upper())
        # A repeat that was caught is its own case: it's money we didn't pay twice.
        keys.append((str(r.get("vendor") or "").lower(), number, r.get("issue") == "duplicate") if number else r["id"])
        if keys[-1] not in best or weight(r) > weight(best[keys[-1]]):
            best[keys[-1]] = r
    return [{**r, "again": None if best[k] is r else "later" if best[k]["at"] >= r["at"] else "before"} for r, k in zip(rows, keys)]


class History:
    def __init__(self):
        url = _setting("KV_REST_API_URL", "UPSTASH_REDIS_REST_URL")
        token = _setting("KV_REST_API_TOKEN", "UPSTASH_REDIS_REST_TOKEN")
        self.box = UpstashBox(url, token) if url and token else MemoryBox()

    @property
    def lasting(self):
        return self.box.lasting

    def _safe(self, *commands):
        """The database must never stop an invoice from being checked."""
        try:
            return self.box.run(*commands)
        except (requests.RequestException, RuntimeError, ValueError) as problem:
            print("history problem:", type(problem).__name__, str(problem)[:200])
            return [None] * len(commands)

    def working(self):
        return self._safe(("PING", PREFIX))[0] is not None if not self.lasting else self._safe(("GET", PREFIX + "ping"), ("SET", PREFIX + "ping", "1"))[1] == "OK"

    # One-off values: the current records, an import waiting for a yes, the inbox position
    def get_value(self, name):
        body = self._safe(("GET", PREFIX + name))[0]
        return json.loads(body) if body else None

    def set_value(self, name, value, seconds=None):
        command = ("SET", PREFIX + name, json.dumps(value, ensure_ascii=False))
        return self._safe(command + (("EX", seconds) if seconds else ()))[0] == "OK"

    def drop_value(self, name):
        self._safe(("DEL", PREFIX + name))

    # Named lists, such as the invoices waiting in the inbox
    def put_items(self, table, items):
        if items:
            self._safe(*[("HSET", PREFIX + table, key, json.dumps(value, ensure_ascii=False)) for key, value in items.items()])

    def items(self, table):
        return [json.loads(r) for r in self._safe(("HVALS", PREFIX + table))[0] or []]

    def item(self, table, key):
        body = self._safe(("HGET", PREFIX + table, key))[0]
        return json.loads(body) if body else None

    # Runs
    def save_run(self, run, summary):
        body = json.dumps(run, ensure_ascii=False, separators=(",", ":"))
        self._safe(("SET", PREFIX + "run:" + run["id"], body), ("HSET", PREFIX + "summaries", run["id"], json.dumps(summary, ensure_ascii=False)))

    def get_run(self, run_id):
        body = self._safe(("GET", PREFIX + "run:" + run_id))[0]
        return json.loads(body) if body else None

    def clear_runs(self):
        """Forget every run for good: the lists, the full copies and the uploaded files."""
        each = [("DEL", f"{PREFIX}{kind}:{row['id']}") for row in self.summaries() for kind in ("run", "file")]
        self._safe(("DEL", PREFIX + "summaries"), ("DEL", PREFIX + "ledger"), *each)

    def summaries(self):
        rows = self._safe(("HVALS", PREFIX + "summaries"))[0] or []
        return count_once(sorted((json.loads(r) for r in rows), key=lambda r: r["at"], reverse=True))

    # Uploaded files, so an old run can show its invoice again
    def save_file(self, run_id, mime, encoded):
        if len(encoded) <= FILE_LIMIT:
            self._safe(("SET", PREFIX + "file:" + run_id, json.dumps({"mime": mime, "data": encoded}), "EX", READING_LIFE))
            return True
        return False

    def get_file(self, run_id):
        body = self._safe(("GET", PREFIX + "file:" + run_id))[0]
        return json.loads(body) if body else None

    # Readings, keyed by the file's fingerprint
    def remember_reading(self, mark, fields):
        self._safe(("SET", PREFIX + "reading2:" + mark, json.dumps(fields, ensure_ascii=False), "EX", READING_LIFE))

    def earlier_reading(self, mark):
        body = self._safe(("GET", PREFIX + "reading2:" + mark))[0]
        return json.loads(body) if body else None

    # Approved uploads join the ledger, so uploading the same invoice twice is caught
    def add_to_ledger(self, run_id, entry):
        self._safe(("HSET", PREFIX + "ledger", run_id, json.dumps(entry, ensure_ascii=False)))

    def ledger(self):
        rows = self._safe(("HVALS", PREFIX + "ledger"))[0] or []
        return [json.loads(r) for r in rows]
