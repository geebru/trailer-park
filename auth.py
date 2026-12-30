"""Optional login. Off unless AUTH_PASSWORD is set; API_TOKEN then lets scripts call /api."""
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from datetime import timedelta

from flask import jsonify, redirect, render_template, request, session, url_for

import engine

MAX_FAILURES = 5          # wrong passwords from one address...
FAILURE_WINDOW = 60       # ...within this many seconds, then that address waits


def _same(given, expected):
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _signing_key(password):
    """Signs the session cookie. The random part is kept in the config folder, so sessions survive a
    restart; mixing the password in means changing it signs everyone out."""
    path = os.path.join(engine.CONFIG_DIR, "session.key")
    try:
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
        with open(path, "rb") as f:
            key = f.read()
        if len(key) < 32:
            raise OSError("the file is too short")
    except OSError as e:
        engine.log.warning(f"Cannot use {path} ({e}): logins will not survive a restart.")
        key = secrets.token_bytes(32)
    return hmac.new(key, password.encode("utf-8"), hashlib.sha256).digest()


def _local_path(target):
    """Where to go after logging in: a path on this app, never another site."""
    return target if re.fullmatch(r"/(?![/\\])[^\\\x00-\x1f]*", target or "") else "/"


def init_app(app):
    password = os.environ.get("AUTH_PASSWORD", "")
    token = os.environ.get("API_TOKEN", "")
    failures = {}             # address -> times of recent wrong passwords
    lock = threading.Lock()

    app.jinja_env.globals["auth_enabled"] = bool(password)
    if password:
        app.config.update(
            SECRET_KEY=_signing_key(password),
            SESSION_COOKIE_NAME="trailer_park_session",
            SESSION_COOKIE_SAMESITE="Lax",
            PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        )

    @app.before_request
    def require_login():
        path = request.path
        if not password or path in ("/health", "/login") or path.startswith("/static/") or session.get("signed_in"):
            return None
        if path.startswith("/api/"):
            if token and _same(request.headers.get("Authorization", ""), f"Bearer {token}"):
                return None
            return jsonify({"error": {"code": "unauthorized", "message": "Log in first."}}), 401
        target = request.full_path.rstrip("?")
        return redirect(url_for("login", next=target if target != "/" else None))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not password:
            return redirect("/")
        target = _local_path(request.values.get("next"))
        if request.method == "GET":
            if session.get("signed_in"):
                return redirect(target)
            return render_template("login.html", next=target, error="")

        address, now = request.remote_addr or "", time.monotonic()
        with lock:
            for key in list(failures):
                failures[key] = [t for t in failures[key] if now - t < FAILURE_WINDOW]
                if not failures[key]:
                    del failures[key]
            if len(failures.get(address, ())) >= MAX_FAILURES:
                return render_template("login.html", next=target,
                                       error="Too many wrong passwords. Wait a minute and try again."), 429
            if not _same(request.form.get("password", ""), password):
                failures.setdefault(address, []).append(now)
                engine.log.warning(f"Wrong password from {address}")
                return render_template("login.html", next=target, error="Wrong password."), 401
            failures.pop(address, None)
        session.clear()
        session.permanent = True
        session["signed_in"] = True
        return redirect(target, code=303)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect("/login", code=303)
