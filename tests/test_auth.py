"""The optional login: what it locks, what stays open, who counts as local, and where it may send you."""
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

import api  # noqa: E402
import auth  # noqa: E402
import engine  # noqa: E402

PASSWORD = "correct horse"


class AuthCase(unittest.TestCase):
    """Each test gets its own settings, with login off and no environment credentials."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = tempfile.TemporaryDirectory()  # may not be the config folder
        self.addCleanup(media.cleanup)
        auth._failures.clear()
        for patcher in (
                mock.patch.object(engine, "CONFIG_DIR", directory.name),
                mock.patch.object(engine, "SETTINGS_FILE", os.path.join(directory.name, "settings.json")),
                mock.patch.dict(engine.SETTINGS, {"auth_password_hash": "", "auth_api_token_hash": "",
                                                  "auth_local_bypass": "off", "media_root": media.name}),
                mock.patch.dict(os.environ, {"AUTH_PASSWORD": "", "API_TOKEN": ""})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = Flask("app", root_path=ROOT)
        auth.init_app(self.app)
        self.app.register_blueprint(api.bp)
        for path in ("/", "/settings", "/health"):
            self.app.add_url_rule(path, path, lambda: "ok")

    def client(self, address="203.0.113.5"):
        client = self.app.test_client()
        client.environ_base["REMOTE_ADDR"] = address
        return client

    def set_password(self, client=None, **more):
        client = client or self.client()
        response = client.put("/api/settings", json={"auth_password": PASSWORD, **more})
        self.assertEqual(response.status_code, 200, response.get_json())
        return client

    def status(self, client, **kwargs):
        return client.get("/api/settings", **kwargs).status_code


class Login(AuthCase):
    def test_no_password_leaves_everything_open(self):
        self.assertEqual(self.status(self.client()), 200)
        self.assertEqual(self.client().get("/settings").status_code, 200)

    def test_setting_a_password_locks_out_everyone_but_whoever_set_it(self):
        owner = self.set_password()
        self.assertEqual(self.status(owner), 200)
        other = self.client()
        self.assertEqual(self.status(other), 401)
        self.assertEqual(other.get("/settings").headers["Location"], "/login?next=/settings")
        self.assertEqual(other.get("/health").status_code, 200)
        response = other.post("/login", data={"password": PASSWORD, "next": "/settings"})
        self.assertEqual(response.headers["Location"], "/settings")
        self.assertEqual(self.status(other), 200)
        other.post("/logout")
        self.assertEqual(self.status(other), 401)

    def test_the_password_is_saved_hashed_and_never_returned(self):
        owner = self.set_password()
        with open(engine.SETTINGS_FILE, encoding="utf-8") as f:
            self.assertNotIn(PASSWORD, f.read())
        body = owner.get("/api/settings").get_data(as_text=True)
        self.assertNotIn(PASSWORD, body)
        self.assertNotIn(engine.cfg("auth_password_hash"), body)

    def test_a_short_password_is_refused(self):
        response = self.client().put("/api/settings", json={"auth_password": "short"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status(self.client()), 200)

    def test_changing_the_password_ends_other_sessions(self):
        owner = self.set_password()
        other = self.client()
        other.post("/login", data={"password": PASSWORD})
        owner.put("/api/settings", json={"auth_password": "another password"})
        self.assertEqual(self.status(owner), 200)
        self.assertEqual(self.status(other), 401)

    def test_turning_login_off_drops_the_token_too(self):
        owner = self.set_password()
        owner.post("/api/settings/api-token", json={})
        owner.put("/api/settings", json={"clear_auth_password": True})
        self.assertEqual(self.status(self.client()), 200)
        self.assertEqual(engine.cfg("auth_api_token_hash"), "")

    def test_the_environment_password_overrides_the_saved_one(self):
        self.set_password()
        os.environ["AUTH_PASSWORD"] = "from the environment"
        client = self.client()
        self.assertEqual(client.post("/login", data={"password": PASSWORD}).status_code, 401)
        self.assertEqual(client.post("/login", data={"password": "from the environment"}).status_code, 303)
        response = client.put("/api/settings", json={"auth_password": "cannot change this"})
        self.assertEqual(response.status_code, 400)

    def test_never_sends_you_to_another_site(self):
        self.set_password()
        for target in ("//evil.example", "/\\evil.example", "https://evil.example", "/\t/evil.example", ""):
            with self.subTest(target=target):
                response = self.client().post("/login", data={"password": PASSWORD, "next": target})
                self.assertEqual(response.headers["Location"], "/")

    def test_repeated_wrong_passwords_have_to_wait(self):
        self.set_password()
        client = self.client()
        for _ in range(auth.MAX_FAILURES):
            self.assertEqual(client.post("/login", data={"password": "wrong"}).status_code, 401)
        self.assertEqual(client.post("/login", data={"password": PASSWORD}).status_code, 429)


class Tokens(AuthCase):
    def test_a_generated_token_opens_the_api_only(self):
        owner = self.set_password()
        token = owner.post("/api/settings/api-token", json={}).get_json()["token"]
        self.assertNotIn(token, owner.get("/api/settings").get_data(as_text=True))
        client, good = self.client(), {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.status(client, headers=good), 200)
        self.assertEqual(client.get("/settings", headers=good).status_code, 302)
        for bad in ("Bearer no", "Bearer ", token):
            self.assertEqual(self.status(client, headers={"Authorization": bad}), 401)
        owner.put("/api/settings", json={"clear_auth_api_token": True})
        self.assertEqual(self.status(client, headers=good), 401)

    def test_the_environment_token_works(self):
        self.set_password()
        os.environ["API_TOKEN"] = "from-the-environment"
        self.assertEqual(self.status(self.client(), headers={"Authorization": "Bearer from-the-environment"}), 200)

    def test_there_is_no_token_without_a_password(self):
        self.assertEqual(self.client().post("/api/settings/api-token", json={}).status_code, 409)


class LocalNetwork(AuthCase):
    def test_local_visitors_log_in_too_unless_told_otherwise(self):
        self.set_password()
        self.assertEqual(self.status(self.client("192.168.1.20")), 401)

    def test_private_addresses_skip_the_login_when_allowed(self):
        self.set_password(auth_local_bypass="on")
        for address in ("127.0.0.1", "10.1.2.3", "172.20.0.1", "192.168.1.20", "::1", "fd00::5", "::ffff:192.168.1.20"):
            with self.subTest(address=address):
                self.assertEqual(self.status(self.client(address)), 200)
        for address in ("203.0.113.5", "172.32.0.1", "100.64.0.1", "2001:db8::1", "::ffff:8.8.8.8"):
            with self.subTest(address=address):
                self.assertEqual(self.status(self.client(address)), 401)

    def test_a_visit_that_looks_proxied_is_not_local(self):
        self.set_password(auth_local_bypass="on")
        for header in auth.FORWARDING_HEADERS:
            with self.subTest(header=header):
                self.assertEqual(self.status(self.client("192.168.1.20"), headers={header: "192.168.1.30"}), 401)
        self.assertEqual(self.status(self.client("192.168.1.20"), headers={"Host": "trailers.example.com"}), 401)
        self.assertEqual(self.status(self.client("192.168.1.20"), headers={"Host": "nas.local:8080"}), 200)

    def test_waitress_keeps_the_forwarding_headers(self):
        # Without this flag Waitress drops them, and every visitor behind a proxy would look local.
        with open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8") as f:
            command = next(line for line in f if line.startswith("CMD ["))
        self.assertIn('"--no-clear-untrusted-proxy-headers"', command)


if __name__ == "__main__":
    unittest.main()
