"""The login, off until a password is set (Settings → Security, or AUTH_PASSWORD).

With one set, a session is needed for everything but /health, /login and /static/. Scripts send an API
token as "Authorization: Bearer <token>", which opens /api only. Settings can also let visitors from the
local network in without logging in. Credentials live in engine.py.
"""
import hashlib
import hmac
import ipaddress
import os
import secrets
import time
from datetime import timedelta

from flask import jsonify, redirect, render_template, request, session, url_for

import engine

# A few wrong passwords from one address, then it has to wait.
MAX_FAILURES = 5
FAILURE_WINDOW = 60
_failures = {}

LOCAL_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10"))
# A reverse proxy connects from a local address for every visitor. These are how most of them say so.
FORWARDING_HEADERS = ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP")


def _session_key():
    """Signs session cookies. Kept in /config so restarts do not log everyone out."""
    path = os.path.join(engine.CONFIG_DIR, "session.key")
    try:
        os.makedirs(engine.CONFIG_DIR, exist_ok=True)
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
        with open(path, "rb") as f:
            key = f.read()
        if len(key) >= 32:
            return key
        engine.log.warning(f"{path} is too short; sessions will end at the next restart.")
    except OSError as e:
        engine.log.warning(f"Could not store the session key, sessions will end at the next restart: {e}")
    return secrets.token_bytes(32)


def from_local_network():
    """True only for a direct visit from a private address. Anything that looks proxied is not local:
    forwarding headers, or a public host name. A proxy that sends neither cannot be told apart."""
    if any(name in request.headers for name in FORWARDING_HEADERS):
        return False
    if not engine.host_allowed(request.headers.get("Host", ""), extra=()):
        return False
    try:
        address = ipaddress.ip_address(str(request.remote_addr).split("%")[0])
    except ValueError:
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return any(address in network for network in LOCAL_NETWORKS)


def _local_path(target):
    """Where to go after logging in: only a path on this app, never another site."""
    target = target or ""
    safe = target.startswith("/") and not target.startswith("//") and "\\" not in target
    return target if safe and target.isprintable() else "/"


def init_app(app):
    app.config.update(SECRET_KEY=_session_key(), SESSION_COOKIE_NAME="trailer_park_session",
                      SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(days=30))

    def fingerprint():
        # Stored in the session: a new or removed password ends the sessions made with the old one.
        _, value = engine.login_credential() or ("", "")
        return hmac.new(app.config["SECRET_KEY"], value.encode("utf-8"), hashlib.sha256).hexdigest()

    def signed_in():
        return bool(engine.login_credential()) and session.get("auth") == fingerprint()

    def sign_in():
        session.clear()
        session.permanent = True
        session["auth"] = fingerprint()

    app.extensions["sign_in"] = sign_in

    @app.context_processor
    def auth_context():
        return {"signed_in": signed_in()}

    @app.before_request
    def require_login():
        path = request.path
        if (not engine.login_credential() or path in ("/health", "/login") or path.startswith("/static/")
                or signed_in() or (engine.cfg("auth_local_bypass") == "on" and from_local_network())):
            return None
        if path.startswith("/api/"):
            scheme, _, given = request.headers.get("Authorization", "").partition(" ")
            if scheme.lower() == "bearer" and engine.api_token_matches(given.strip()):
                return None
            return jsonify({"error": {"code": "unauthorized", "message": "Log in first."}}), 401
        wanted = request.full_path.rstrip("?")
        return redirect(url_for("login", next=wanted if wanted != "/" else None))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        target = _local_path(request.values.get("next"))
        if not engine.login_credential() or signed_in():
            return redirect(target)
        error, status = "", 200
        if request.method == "POST":
            now, address = time.monotonic(), request.remote_addr
            recent = [t for t in _failures.get(address, []) if now - t < FAILURE_WINDOW]
            if len(recent) >= MAX_FAILURES:
                error, status = "Too many wrong passwords. Wait a minute and try again.", 429
            elif engine.password_matches(request.form.get("password", "")):
                _failures.pop(address, None)
                sign_in()
                return redirect(target, code=303)
            else:
                _failures[address] = recent + [now]
                engine.log.warning(f"Failed login from {address}.")
                error, status = "Wrong password.", 401
        return render_template("login.html", error=error, next=target), status

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"), code=303)
