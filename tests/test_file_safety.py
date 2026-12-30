"""The file safety rules in AGENTS.md ("Behavior to keep"): this app deletes and renames files.

    python -m unittest discover -s tests -v

engine.py needs Linux (fcntl). Nothing here touches the network or runs yt-dlp.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

_config = tempfile.TemporaryDirectory()
os.environ["SETTINGS_FILE"] = os.path.join(_config.name, "settings.json")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402  (reads SETTINGS_FILE when imported)

TITLE, YEAR = "Film [Cut]: Ünïcode", 2001
NAME = f"{E.filename_safe_title(TITLE)} ({YEAR}).trailer"


class FakeYtdlp:
    """Stands in for subprocess.Popen: writes the file yt-dlp was asked for, or fails."""

    def __init__(self, succeed):
        self.succeed = succeed

    def __call__(self, cmd, **_):
        output = cmd[cmd.index("-o") + 1].replace("%(ext)s", "mkv")
        # A failed run still leaves a partial file behind, as yt-dlp can.
        with open(output, "wb") as f:
            f.write(b"new" if self.succeed else b"partial")
        code = 0 if self.succeed else 1
        return mock.Mock(stdout=iter(["ERROR: nope\n"] if code else []),
                         wait=mock.Mock(return_value=code), poll=mock.Mock(return_value=code))


class FileSafetyTest(unittest.TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.root = os.path.realpath(media.name)
        self.folder = os.path.join(self.root, "Film (2001)")
        os.makedirs(self.folder)
        settings = mock.patch.dict(E.SETTINGS, {
            "media_root": self.root, "trailer_folder": "trailers", "container": "mkv",
            "filename_template": "{title} ({year}).trailer", "discord_webhook_url": "",
        })
        settings.start()
        self.addCleanup(settings.stop)
        self.movie = self.make("Film (2001).mkv", b"movie")

    def make(self, rel, data=b"old"):
        path = os.path.join(self.folder, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, n), self.folder).replace(os.sep, "/")
                      for d, _, names in os.walk(self.folder) for n in names)


class Detection(FileSafetyTest):
    def test_only_trailers_are_detected(self):
        in_folder = self.make("Trailers/anything.mp4")
        beside = self.make("Film-trailer.mkv")
        self.make("Film.trailer.srt")
        self.make("Extras/Film-trailer.mkv")
        self.make("trailers/.hidden.mkv")
        self.make("trailers/x.trailer-park-new-1.mkv")
        found = [os.path.normpath(p) for p in E.find_trailer_files(self.folder)]
        self.assertCountEqual(found, [os.path.normpath(p) for p in (in_folder, beside)])

    def test_a_large_file_ending_in_trailer_is_not_a_trailer(self):
        self.make("The Trailer.mkv", b"x" * 20)
        with mock.patch.object(E, "ROOT_TRAILER_MAX_BYTES", 10):
            self.assertEqual(E.find_trailer_files(self.folder), [])


class FileActions(FileSafetyTest):
    def test_actions_refuse_anything_but_a_detected_trailer(self):
        self.make("trailers/a.mkv")
        outside = os.path.join(self.root, "other-trailer.mkv")
        with open(outside, "wb") as f:
            f.write(b"not this title")
        before = self.files()
        for path in (self.movie, outside, os.path.join(self.folder, "trailers", "..", "Film (2001).mkv"), ""):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    E.delete_trailer_files(self.folder, [path])
                with self.assertRaises(ValueError):
                    E.rename_trailer_to_naming(self.folder, TITLE, YEAR, path)
        self.assertEqual(self.files(), before)
        self.assertTrue(os.path.exists(outside))

    def test_delete_keeps_the_movie(self):
        E.delete_trailer_files(self.folder, [self.make("trailers/a.mkv")])
        self.assertEqual(self.files(), ["Film (2001).mkv"])

    def test_delete_keeps_a_folder_that_still_holds_something(self):
        self.make("trailers/notes.txt")
        E.delete_trailer_files(self.folder, [self.make("trailers/a.mkv")])
        self.assertEqual(self.files(), ["Film (2001).mkv", "trailers/notes.txt"])

    def test_rename_never_overwrites(self):
        source = self.make("trailers/a.mkv", b"source")
        # Occupy the target with a folder, so the title still has a single trailer file.
        os.makedirs(os.path.join(self.folder, "trailers", f"{NAME}.mkv"))
        with self.assertRaises(ValueError):
            E.rename_trailer_to_naming(self.folder, TITLE, YEAR, source)
        result = E.rename_all([{"connection_id": "c", "id": 1, "title": TITLE, "year": YEAR,
                                "folder": self.folder, "name_differs": True}], "Test")
        self.assertEqual(result["renamed"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(self.read(source), b"source")

    def test_rename_never_overwrites_another_trailer(self):
        source = self.make("trailers/a.mkv", b"source")
        target = self.make(f"trailers/{NAME}.mkv", b"target")
        with self.assertRaises(ValueError):
            E.rename_trailer_to_naming(self.folder, TITLE, YEAR, source)
        self.assertEqual((self.read(source), self.read(target)), (b"source", b"target"))


class Downloads(FileSafetyTest):
    """Replace and Force: old files go only after the new one has arrived."""

    def ytdlp(self, succeed):
        patcher = mock.patch.object(E.subprocess, "Popen", FakeYtdlp(succeed))
        patcher.start()
        self.addCleanup(patcher.stop)

    def replace(self):
        candidate = {"key": "abcdefghijk", "name": "Official Trailer", "score": 1}
        with mock.patch.object(E, "fetch_and_score", return_value=([candidate], [])):
            return E.handle_grab(TITLE, YEAR, 1, "movie", self.folder, replace_others=True)[0]["status"]

    def force(self):
        item = {"title": TITLE, "year": YEAR, "path": self.folder, "source": "radarr", "id": 1}
        return E._force_item(item, None, "abcdefghijk", "Web UI")[0]["status"]

    def test_failure_keeps_every_old_file(self):
        self.ytdlp(succeed=False)
        self.make(f"trailers/{NAME}.mkv")
        self.make("trailers/other.mkv")
        before = self.files()
        for grab in (self.replace, self.force):
            with self.subTest(grab=grab.__name__):
                self.assertEqual(grab(), "download_failed")
                self.assertEqual(self.files(), before)
                self.assertEqual(self.read(os.path.join(self.folder, "trailers", f"{NAME}.mkv")), b"old")

    def test_success_removes_old_trailers_and_nothing_else(self):
        self.ytdlp(succeed=True)
        for grab in (self.replace, self.force):
            with self.subTest(grab=grab.__name__):
                self.make(f"trailers/{NAME}.mkv")
                self.make("trailers/other.mkv")
                self.make("Film-trailer.mp4")
                self.assertEqual(grab(), "downloaded")
                self.assertEqual(self.files(), ["Film (2001).mkv", f"trailers/{NAME}.mkv"])
                self.assertEqual(self.read(os.path.join(self.folder, "trailers", f"{NAME}.mkv")), b"new")
                self.assertEqual(self.read(self.movie), b"movie")


if __name__ == "__main__":
    unittest.main()
