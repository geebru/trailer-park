"""API keys stay with their server, the media folder is limited, and request bodies are capped."""
import http.server
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app as app_module  # noqa: E402
import engine  # noqa: E402


def serve(test, location=None):
    """A local server that answers {} or redirects /start to `location`. Returns (url, keys it was sent)."""
    keys = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            keys.append(self.headers.get("X-Api-Key"))
            if location and self.path == "/start":
                self.send_response(302)
                self.send_header("Location", location)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return f"http://127.0.0.1:{server.server_port}", keys


class Redirects(unittest.TestCase):
    def test_a_key_is_not_sent_to_another_server(self):
        other, received = serve(self)
        url, _ = serve(self, location=f"{other}/taken")
        with self.assertRaisesRegex(RuntimeError, "redirected to"):
            engine.json_get(f"{url}/start", headers={"X-Api-Key": "secret"})
        self.assertEqual(received, [])

    def test_a_redirect_on_the_same_server_is_followed(self):
        url, received = serve(self, location="/next")
        self.assertEqual(engine.json_get(f"{url}/start", headers={"X-Api-Key": "secret"}), {})
        self.assertEqual(received, ["secret", "secret"])

    def test_only_the_same_host_may_move_to_https(self):
        handler = engine._SameServerRedirect()
        request = engine.urllib.request.Request("http://radarr:7878/api")
        follow = lambda url: handler.redirect_request(request, None, 302, "Found", {}, url)
        self.assertEqual(follow("https://radarr/api").full_url, "https://radarr/api")
        for url in ("https://other/api", "http://radarr:9999/api"):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                follow(url)


class MediaFolder(unittest.TestCase):
    def test_the_root_and_the_apps_folders_are_refused(self):
        with tempfile.TemporaryDirectory() as media, tempfile.TemporaryDirectory() as config:
            os.mkdir(os.path.join(config, "bin"))
            with mock.patch.object(engine, "CONFIG_DIR", config):
                for path in ("/", f"{media}/../..", config, os.path.join(config, "bin"), ROOT):
                    with self.subTest(path=path), self.assertRaisesRegex(ValueError, "cannot be"):
                        engine.validate_media_root(path)
                self.assertEqual(engine.validate_media_root(media), media)


class RequestSize(unittest.TestCase):
    def test_a_large_body_is_refused(self):
        response = app_module.app.test_client().put(
            "/api/settings", data=b" " * (3 * 1024 * 1024), content_type="application/json",
            headers={"Host": "localhost"})
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_json()["error"]["code"], "too_large")

    def test_waitress_has_the_same_limit(self):
        with open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8") as f:
            command = next(line for line in f if line.startswith("CMD ["))
        self.assertIn(f'"--max-request-body-size={app_module.app.config["MAX_CONTENT_LENGTH"]}"', command)


if __name__ == "__main__":
    unittest.main()
