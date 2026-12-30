"""The optional login: what it locks, what stays open, and where it may send you."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_config = tempfile.TemporaryDirectory()
os.environ.setdefault("SETTINGS_FILE", os.path.join(_config.name, "settings.json"))
sys.path.insert(0, ROOT)

from flask import Flask  # noqa: E402

import auth  # noqa: E402

JSON = {"Accept": "application/json"}


def client(password="secret", token="tok"):
    app = Flask("app", root_path=ROOT)
    with mock.patch.dict(os.environ, {"AUTH_PASSWORD": password, "API_TOKEN": token}):
        auth.init_app(app)
    for path in ("/", "/settings", "/api/settings", "/health"):
        app.add_url_rule(path, path, lambda: "ok")
    return app.test_client()


class Login(unittest.TestCase):
    def test_no_password_leaves_everything_open(self):
        c = client(password="")
        for path in ("/", "/api/settings"):
            self.assertEqual(c.get(path).status_code, 200)

    def test_locked_until_logged_in_and_again_after_logout(self):
        c = client()
        self.assertEqual(c.get("/api/settings", headers=JSON).status_code, 401)
        self.assertEqual(c.get("/settings").headers["Location"], "/login?next=/settings")
        self.assertEqual(c.get("/health").status_code, 200)
        response = c.post("/login", data={"password": "secret", "next": "/settings"})
        self.assertEqual(response.headers["Location"], "/settings")
        self.assertEqual(c.get("/api/settings").status_code, 200)
        c.post("/logout")
        self.assertEqual(c.get("/api/settings").status_code, 401)

    def test_token_opens_the_api_only(self):
        c = client()
        good = {"Authorization": "Bearer tok"}
        self.assertEqual(c.get("/api/settings", headers=good).status_code, 200)
        self.assertEqual(c.get("/settings", headers=good).status_code, 302)
        self.assertEqual(c.get("/api/settings", headers={"Authorization": "Bearer no"}).status_code, 401)
        self.assertEqual(client(token="").get("/api/settings", headers={"Authorization": "Bearer "}).status_code, 401)

    def test_never_sends_you_to_another_site(self):
        for target in ("//evil.example", "/\\evil.example", "https://evil.example", "/\t/evil.example", ""):
            with self.subTest(target=target):
                response = client().post("/login", data={"password": "secret", "next": target})
                self.assertEqual(response.headers["Location"], "/")

    def test_repeated_wrong_passwords_have_to_wait(self):
        c = client()
        for _ in range(auth.MAX_FAILURES):
            self.assertEqual(c.post("/login", data={"password": "wrong"}).status_code, 401)
        self.assertEqual(c.post("/login", data={"password": "secret"}).status_code, 429)


if __name__ == "__main__":
    unittest.main()
