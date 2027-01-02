"""Which trailer the preferred language and fallback settings pick, with a fake TMDB.

    python -m unittest discover -s tests

Linux only, because engine.py needs fcntl.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

_config = tempfile.mkdtemp(prefix="trailer-park-test-")
for _name, _file in (
    ("SETTINGS_FILE", "settings.json"),
    ("ACTIVITY_FILE", "activity.jsonl"),
    ("TRAILER_METADATA_FILE", "trailers.json"),
    ("IGNORED_FILE", "ignored.json"),
    ("WATCH_STATE_FILE", "watch-state.json"),
    ("DOWNLOAD_SLOT_DIR", "slots"),
):
    os.environ.setdefault(_name, os.path.join(_config, _file))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402


def video(key, language, kind="Trailer", official=True):
    return {"key": key, "name": key, "site": "YouTube", "type": kind, "official": official, "iso_639_1": language}


class PreferredLanguage(unittest.TestCase):
    def pick(self, videos, language="", fallback="on", original="en", media_type="movie", seasons=None):
        """Keys in the order they would be tried, and the TMDB languages asked for."""
        asked = []
        seasons = seasons or {}

        def tmdb_get(path, params=None):
            if not path.endswith("/videos"):
                return {"original_language": original, "seasons": [{"season_number": n} for n in seasons]}
            asked.append(params["include_video_language"].split(","))
            if "/season/" in path:
                return {"results": seasons[int(path.split("/season/")[1].split("/")[0])]}
            return {"results": videos}

        settings = {"preferred_language": language, "language_fallback": fallback,
                    "preferred_terms": "official,trailer,teaser", "excluded_terms": "", "season_fallback": "first"}
        with mock.patch.object(E, "tmdb_get", tmdb_get), mock.patch.dict(E.SETTINGS, settings):
            scored, _excluded = E.fetch_and_score(1, media_type)
        for languages in asked:                      # TMDB drops everything after the fifth
            self.assertLessEqual(len(languages), 5)
        return [c["key"] for c in scored], asked[0]

    def test_no_preference_ranks_by_score_then_english(self):
        keys, asked = self.pick([video("de", "de"), video("en", "en"), video("teaser", "en", "Teaser")])
        self.assertEqual(keys, ["en", "de", "teaser"])
        self.assertEqual(asked, ["en", "null"])

    def test_preferred_language_outranks_score(self):
        keys, asked = self.pick([video("en", "en"), video("de", "de", "Teaser", False)], "de")
        self.assertEqual(keys, ["de", "en"])
        self.assertEqual(asked, ["en", "de", "null"])

    def test_a_missing_preferred_language_leaves_the_default_scoring(self):
        videos = [video("ja", "ja"), video("en", "en", "Teaser", False)]
        self.assertEqual(self.pick(videos, "de", original="ja")[0], self.pick(videos, original="ja")[0])

    def test_original(self):
        keys, _ = self.pick([video("en", "en"), video("ja", "ja")], "original", original="ja")
        self.assertEqual(keys, ["ja", "en"])

    def test_fallback_off_keeps_only_the_language(self):
        videos = [video("en", "en"), video("de", "de"), video("untagged", None)]
        self.assertEqual(self.pick(videos, "de", "off")[0], ["de"])
        self.assertEqual(self.pick(videos, "fr", "off")[0], [])

    def test_cantonese_titles_match_chinese_videos(self):
        for language in ("original", "zh"):
            keys, asked = self.pick([video("en", "en"), video("zh", "zh")], language, "off", original="cn")
            self.assertEqual(keys, ["zh"])
            self.assertIn("zh", asked)
            self.assertIn("cn", asked)

    def test_season_trailer_in_the_language_beats_the_show_trailer_in_another(self):
        seasons = {1: [video("s1-en", "en")], 2: [video("s2-de", "de")]}
        keys, _ = self.pick([video("show-en", "en")], "de", media_type="tv", seasons=seasons)
        self.assertEqual(keys, ["s2-de", "show-en"])
        keys, _ = self.pick([video("show-en", "en")], media_type="tv", seasons=seasons)
        self.assertEqual(keys, ["show-en"])

    def test_falling_back_is_logged_as_a_warning(self):
        def warnings(language, candidate):
            settings = {"preferred_language": language}
            with mock.patch.dict(E.SETTINGS, settings), \
                    mock.patch.object(E, "download", return_value={"ok": True}), \
                    mock.patch.object(E, "log_step") as log_step:
                E.try_candidates([{"key": "k", "name": "n", **candidate}], "out", [])
            return [c.kwargs["text"] for c in log_step.call_args_list
                    if c.kwargs.get("level") == E.logging.WARNING]

        self.assertEqual(warnings("", {"language": "en"}), [])
        self.assertEqual(warnings("nl", {"language": "nl", "preferred": True}), [])
        self.assertEqual(
            warnings("nl", {"language": "en", "preferred": False}),
            ["Not in the preferred language (nl): falling back to a trailer in en."])
        self.assertIn("an unknown language", warnings("original", {"via_search": True})[0])

    def test_downloaded_trailer_is_compared_with_the_preference(self):
        def check(preference, **record):
            with mock.patch.dict(E.SETTINGS, {"preferred_language": preference}):
                return E.trailer_language(record)

        self.assertEqual(check("", language="en"), ("en", None))
        self.assertEqual(check("nl", language="nl"), ("nl", True))
        self.assertEqual(check("nl", language="en"), ("en", False))
        self.assertEqual(check("zh", language="cn"), ("cn", True))
        self.assertEqual(check("original", language="ja", original_language="ja"), ("ja", True))
        self.assertEqual(check("original", language="en"), ("en", None))
        for unknown in ("unknown", "untagged", "xx", ""):
            self.assertEqual(check("nl", language=unknown), (None, None))

    def test_settings_validation(self):
        with mock.patch.dict(E.SETTINGS, {"media_root": _config}):
            for value in ("German", "d", "de,en"):
                with self.assertRaises(ValueError):
                    E.apply_settings_update({"preferred_language": value})


if __name__ == "__main__":
    unittest.main()
