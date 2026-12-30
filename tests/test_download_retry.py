"""Retries and batch pacing around engine.download. No network, no waiting."""
import os
import sys
import tempfile
import unittest
from unittest import mock

_config = tempfile.TemporaryDirectory()
os.environ.setdefault("SETTINGS_FILE", os.path.join(_config.name, "settings.json"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402

OK = {"ok": True, "duration": 1, "path": "x.mkv"}


def failed(error):
    return {"ok": False, "duration": 1, "error": error}


class Retry(unittest.TestCase):
    def run_download(self, *results):
        with mock.patch.object(E, "download_once", side_effect=list(results)) as once, \
                mock.patch.object(E, "wait_unless_cancelled", return_value=True) as wait:
            result = E.download("abcdefghijk", "out")
        delays = [c.args[0] for c in wait.call_args_list]
        return result, once.call_count, delays

    def test_a_temporary_failure_is_retried_until_it_works(self):
        result, calls, delays = self.run_download(failed("ERROR: HTTP Error 429: Too Many Requests"), OK)
        self.assertEqual((result, calls, delays), (OK, 2, [10]))

    def test_it_gives_up_after_the_last_delay(self):
        error = failed("ERROR: Read timed out.")
        result, calls, delays = self.run_download(error, error, error)
        self.assertEqual((result, calls, delays), (error, 3, [10, 30]))

    def test_other_failures_are_not_retried(self):
        for message in ("ERROR: Video unavailable", "Sign in to confirm you're not a bot",
                        "yt-dlp timed out after 900 seconds.", "No space left on device"):
            with self.subTest(message=message):
                self.assertEqual(self.run_download(failed(message))[1:], (1, []))

    def test_cancel_during_the_wait_stops(self):
        with mock.patch.object(E, "download_once", return_value=failed("connection reset")) as once, \
                mock.patch.object(E, "wait_unless_cancelled", return_value=False):
            self.assertTrue(E.download("abcdefghijk", "out")["cancelled"])
        self.assertEqual(once.call_count, 1)


class Pacing(unittest.TestCase):
    def pauses(self, sink):
        with mock.patch.object(E, "current_sink", return_value=sink), \
                mock.patch.object(E, "_next_batch_download", 0.0), \
                mock.patch.object(E.time, "monotonic", return_value=100.0), \
                mock.patch.object(E, "wait_unless_cancelled", return_value=True) as wait:
            for _ in range(3):
                E.pace_batch_download()
        return [c.args[0] for c in wait.call_args_list]

    def test_batch_downloads_are_spaced(self):
        self.assertEqual(self.pauses(mock.Mock(batch=object())), [0, 5, 10])

    def test_a_single_grab_is_not_delayed(self):
        self.assertEqual(self.pauses(mock.Mock(batch=None)), [])


if __name__ == "__main__":
    unittest.main()
