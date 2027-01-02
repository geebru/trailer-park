"""Subtitles are added after a download and never make it fail. yt-dlp and ffmpeg are faked.

    python -m unittest discover -s tests

Linux only, because engine.py needs fcntl.
"""
import os
import subprocess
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


class Subtitles(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="trailer-park-subs-")
        self.base = os.path.join(self.folder, "Film.trailer-park-new-1")
        self.video = f"{self.base}.mkv"
        with open(self.video, "wb") as f:
            f.write(b"video")

    def add(self, language="de", tracks=("de",), fetch_code=0, ffmpeg_error=None, ext="mkv"):
        self.commands = []

        def run(cmd, **kwargs):
            self.commands.append(cmd)
            if cmd[0] == "ffmpeg":
                if ffmpeg_error:
                    raise ffmpeg_error
                with open(cmd[-1], "wb") as f:
                    f.write(b"muxed")
            else:
                for code in tracks:
                    with open(f"{self.base}.subs.{code}.vtt", "w") as f:
                        f.write("WEBVTT\n")
            return subprocess.CompletedProcess(cmd, fetch_code, "", "ERROR: HTTP Error 429")

        with mock.patch.object(E.subprocess, "run", run), \
                mock.patch.dict(E.SETTINGS, {"subtitle_language": language}):
            return E.add_subtitles("abc123abc12", self.video, self.base, ext, [])

    def test_off_asks_for_nothing(self):
        self.assertEqual(self.add(language=""), (self.video, ""))
        self.assertEqual(self.commands, [])

    def test_embeds_the_plain_track(self):
        path, note = self.add(tracks=("de-DE-abc", "de"))
        self.assertEqual((path, note), (f"{self.base}.muxed.mkv", "added de subtitles"))
        fetch, mux = self.commands
        self.assertNotIn("--write-auto-subs", fetch)
        self.assertIn(f"{self.base}.subs.de.vtt", mux)
        self.assertIn("language=deu", mux)
        self.assertEqual(mux[mux.index("-c:s") + 1], "srt")

    def test_mp4_uses_its_own_subtitle_codec(self):
        self.add(ext="mp4")
        self.assertEqual(self.commands[1][self.commands[1].index("-c:s") + 1], "mov_text")

    def test_video_without_captions_is_kept(self):
        self.assertEqual(self.add(tracks=()), (self.video, "no de subtitles on this video"))

    def test_failures_keep_the_video(self):
        failed = (self.video, "subtitles (de) could not be added")
        self.assertEqual(self.add(tracks=(), fetch_code=1), failed)
        self.assertEqual(self.add(ffmpeg_error=subprocess.CalledProcessError(1, "ffmpeg")), failed)
        self.assertEqual(self.add(ffmpeg_error=subprocess.TimeoutExpired("ffmpeg", 120)), failed)
        self.assertEqual(self.add(ffmpeg_error=OSError("no ffmpeg")), failed)

    def test_setting_is_validated(self):
        with self.assertRaises(ValueError):
            E.validate_settings_scalars({**E.SETTINGS, "subtitle_language": "original"})


if __name__ == "__main__":
    unittest.main()
