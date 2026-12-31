"""The file safety rules in AGENTS.md ("Behavior to keep"): this app deletes and renames files.

    python -m unittest discover -s tests -v

engine.py needs Linux (fcntl). Nothing here touches the network or runs yt-dlp.
"""
import os
import subprocess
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


class NamingCannotReachMedia(FileSafetyTest):
    def use(self, **settings):
        patcher = mock.patch.dict(E.SETTINGS, settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    def grab(self, stem):
        with mock.patch.object(E.subprocess, "Popen", FakeYtdlp(True)) as _:
            return E.download("abcdefghijk", os.path.join(self.folder, stem))

    def test_settings_refuse_naming_that_could_reach_media(self):
        for folder, template in (("", "{title} ({year})"), ("", "{title} trailer {year}"),
                                 ("Season 01", "{title}"), ("Specials", "{title}"),
                                 ("extras", "{title}"), ("trailers/Featurettes", "{title}")):
            with self.subTest(folder=folder, template=template), self.assertRaises(ValueError):
                E.validate_naming(folder, template)
        for folder, template in (("trailers", "{title}"), ("extras/trailers", "{title}"),
                                 ("", "{title} ({year}).trailer"), ("", "{title}-trailer")):
            E.validate_naming(folder, template)

    def test_a_download_never_replaces_the_movie(self):
        self.use(trailer_folder="", filename_template="{title} ({year})")
        result = self.grab("Film (2001)")
        self.assertFalse(result["ok"])
        self.assertIn("must end in 'trailer'", result["error"])
        self.assertEqual(self.read(self.movie), b"movie")
        self.assertEqual(self.files(), ["Film (2001).mkv"])

    def test_a_download_leaves_a_large_file_at_the_target_alone(self):
        target = self.make("trailers/Film.mkv", b"x" * 20)
        with mock.patch.object(E, "ROOT_TRAILER_MAX_BYTES", 10):
            self.assertFalse(self.grab(os.path.join("trailers", "Film"))["ok"])
        self.assertEqual(self.read(target), b"x" * 20)

    def test_episodes_are_never_trailers(self):
        self.make("Season 01/Show - S01E01.mkv")
        self.make("Show - S01E02 - The Trailer.mkv")
        self.use(trailer_folder="Season 01")
        self.assertEqual(E.find_trailer_files(self.folder), [])


@unittest.skipUnless(os.path.exists("/bin/sh"), "needs a POSIX shell")
class ManualScript(FileSafetyTest):
    """scripts/trailer-park.sh, with a fake yt-dlp on the PATH."""

    def run_script(self, trailer_folder="trailers", template="{title} ({year}).trailer", succeed=True):
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(repo, "scripts", "trailer-park.sh"), encoding="utf-8") as f:
            script = f.read()
        script = script.replace('TRAILER_FOLDER="trailers"', f'TRAILER_FOLDER="{trailer_folder}"')
        script = script.replace('FILENAME_TEMPLATE="{title} ({year}).trailer"', f'FILENAME_TEMPLATE="{template}"')
        fake = ('#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done\n'
                'printf new > "$(printf %s "$out" | sed "s/%(ext)s/mkv/")"\n'
                f'exit {0 if succeed else 1}\n')
        for name, text in (("script.sh", script), ("yt-dlp", fake)):
            with open(os.path.join(tools.name, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        os.chmod(os.path.join(tools.name, "yt-dlp"), 0o755)
        return subprocess.run(
            ["/bin/sh", os.path.join(tools.name, "script.sh"), "--yt-id", "abcdefghijk",
             "--title", "Film", "--year", "2001", "--output", self.folder],
            env={**os.environ, "PATH": tools.name + os.pathsep + os.environ["PATH"]},
            capture_output=True, text=True, timeout=60)

    def test_an_empty_trailer_folder_keeps_the_movie(self):
        self.make("Film (2001) Bluray.mkv", b"movie")
        self.assertEqual(self.run_script(trailer_folder="").returncode, 0)
        self.assertEqual(self.files(), ["Film (2001) Bluray.mkv", "Film (2001).mkv", "Film (2001).trailer.mkv"])
        self.assertEqual(self.read(self.movie), b"movie")

    def test_it_refuses_a_name_that_is_the_movies(self):
        self.assertNotEqual(self.run_script(trailer_folder="", template="{title} ({year})").returncode, 0)
        self.assertEqual(self.read(self.movie), b"movie")

    def test_a_failed_download_keeps_the_old_trailer(self):
        old = self.make("trailers/Film (2001).trailer.mkv")
        other = self.make("trailers/another.mkv")
        self.assertNotEqual(self.run_script(succeed=False).returncode, 0)
        self.assertEqual((self.read(old), self.read(other)), (b"old", b"old"))
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual((self.read(old), self.read(other)), (b"new", b"old"))

    def test_a_download_removes_older_trailers_only(self):
        self.make("trailers/Film-trailer.mp4")
        self.make("trailers/Old Name (2001).Trailer2.mkv")
        self.make("trailers/another.mkv")
        self.make("trailers/Show S01E01 trailer.mkv")
        self.make("trailers/Film-trailer.srt")
        self.make("Film (2001)-trailer.mkv")
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.files(), [
            "Film (2001)-trailer.mkv", "Film (2001).mkv", "trailers/Film (2001).trailer.mkv",
            "trailers/Film-trailer.srt", "trailers/Show S01E01 trailer.mkv", "trailers/another.mkv"])

    def test_nothing_is_removed_without_a_trailer_folder(self):
        self.make("Film-trailer.mkv")
        self.assertEqual(self.run_script(trailer_folder="/").returncode, 0)
        self.assertEqual(self.files(), ["Film (2001).mkv", "Film (2001).trailer.mkv", "Film-trailer.mkv"])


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
