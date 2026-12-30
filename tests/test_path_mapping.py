"""Path mapping between what an Arr reports and what this container sees."""
import os
import sys
import tempfile
import unittest

_config = tempfile.TemporaryDirectory()
os.environ.setdefault("SETTINGS_FILE", os.path.join(_config.name, "settings.json"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine as E  # noqa: E402

MAPPED = {"path_from": "/data/media", "path_to": "/media"}
BASE = {"id": "a", "name": "A", "type": "radarr", "url": "http://radarr:7878", "api_key": "k"}


class Mapping(unittest.TestCase):
    def test_only_whole_folder_prefixes_are_replaced(self):
        for reported, seen in (("/data/media/movies/Dune (2021)", "/media/movies/Dune (2021)"),
                               ("/data/media", "/media"),
                               ("/data/media-4k/Dune", "/data/media-4k/Dune"),
                               ("/other/Dune", "/other/Dune"), ("", "")):
            with self.subTest(reported=reported):
                self.assertEqual(E.map_arr_path(reported, MAPPED), seen)

    def test_windows_arr(self):
        connection = {"path_from": "D:\\Media", "path_to": "/media"}
        self.assertEqual(E.map_arr_path("D:\\Media\\Movies\\Dune", connection), "/media/Movies/Dune")

    def test_no_mapping_changes_nothing(self):
        self.assertEqual(E.map_arr_path("/data/media/Dune", {}), "/data/media/Dune")

    def test_arr_items_are_mapped(self):
        item = E.normalize_radarr({"id": 1, "path": "/data/media/Dune", "rootFolderPath": "/data/media"}, MAPPED)
        self.assertEqual((item["path"], item["root_folder"]), ("/media/Dune", "/media"))


class Validation(unittest.TestCase):
    def save(self, existing=None, **fields):
        return E.validate_connections([{**BASE, **fields}], existing_connections=existing or [BASE])[0]

    def test_both_paths_or_neither(self):
        for fields in ({"path_from": "/a"}, {"path_to": "/b"}, {"path_from": "a", "path_to": "/b"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.save(**fields)

    def test_left_out_keeps_the_mapping_and_blank_clears_it(self):
        saved = self.save(path_from="/data/media/", path_to="/media/")
        self.assertEqual((saved["path_from"], saved["path_to"]), ("/data/media", "/media"))
        self.assertEqual(self.save(existing=[saved])["path_to"], "/media")
        self.assertEqual(self.save(existing=[saved], path_from="", path_to="")["path_to"], "")


if __name__ == "__main__":
    unittest.main()
