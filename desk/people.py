"""Who is using the app. Two logins, because two people should agree before money goes out.

Finance checks invoices, answers questions and marks them as paid.
The Warehouse counts what arrived. Neither can do the other's job, and the server checks that, not only the screen.

This is a demo, so the login page fills the details in. Set FINANCE_PASSWORD and WAREHOUSE_PASSWORD
to use your own passwords. The login page then leaves the password box empty.
"""
import hashlib
import hmac
import os
import re
import secrets

ROLES = {"finance": {"title": "Finance", "name": "Meera Joshi"}, "warehouse": {"title": "Warehouse", "name": "Ravi Kale"}}
FINANCE_ONLY = "Only Finance can do this. Log in as Finance."
WAREHOUSE_ONLY = "Only the Warehouse can record a delivery. That way nobody approves their own count."


class LoginProblem(Exception):
    """The login didn't work. The message says why."""


def _password(role):
    return os.environ.get(f"{role.upper()}_PASSWORD", "").strip()


def secret():
    """Signs the login cookie. It has to stay the same between servers, so it's worked out from a key only the server has."""
    base = next((os.environ[k] for k in ("SECRET_KEY", "KV_REST_API_TOKEN", "GEMINI_API_KEY") if os.environ.get(k)), None)
    return hashlib.sha256(f"invoice desk login {base}".encode()).hexdigest() if base else secrets.token_hex(32)


def logins():
    """What the login page needs. The demo password is only shown while nobody has set their own."""
    return [{"role": role, **details, "password": None if _password(role) else f"{role}-demo"} for role, details in ROLES.items()]


def log_in(role, name, password):
    if role not in ROLES:
        raise LoginProblem("Choose Finance or Warehouse.")
    name = re.sub(r"\s+", " ", re.sub(r"[^\w .'\-]", "", str(name or ""))).strip()[:40]
    if len(name) < 2:
        raise LoginProblem("Type your name. It's saved next to everything you do.")
    if not hmac.compare_digest(str(password or "").encode(), (_password(role) or f"{role}-demo").encode()):
        raise LoginProblem("That password isn't right. Try again.")
    return {"role": role, "name": name, "title": ROLES[role]["title"]}
