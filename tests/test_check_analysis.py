"""Tests für die Analyse-Prüfung in check_analysis.py (ohne Rekordbox-Datenbank)."""
import unittest
from types import SimpleNamespace

from check_analysis import find_unanalysed, is_analysed, is_local_file


def song(song_id: str, path: str = "/Music/Song.aiff", analysed: int = 105, data_path: str = "/PIONEER/ANLZ0000.DAT"):
    return SimpleNamespace(ID=song_id, FolderPath=path, Analysed=analysed, AnalysisDataPath=data_path)


class IsLocalFileTest(unittest.TestCase):
    def test_local_paths_count(self):
        self.assertTrue(is_local_file(song("1", path="/Users/me/Music/Song.aiff")))

    def test_streams_and_empty_paths_do_not_count(self):
        for path in ("/v4/catalog/tracks/27021369/", "spotify:track:0xzBmAsCfu3AzX1W0GYtMJ", "", None):
            self.assertFalse(is_local_file(song("1", path=path)), path)


class IsAnalysedTest(unittest.TestCase):
    def test_analysed_with_data_file(self):
        self.assertTrue(is_analysed(song("1")))

    def test_missing_analysis_data_means_not_analysed(self):
        self.assertFalse(is_analysed(song("1", analysed=74, data_path="")))
        self.assertFalse(is_analysed(song("1", analysed=105, data_path=None)))

    def test_analysed_flag_zero_means_not_analysed(self):
        self.assertFalse(is_analysed(song("1", analysed=0)))
        self.assertFalse(is_analysed(song("1", analysed=None)))


class FindUnanalysedTest(unittest.TestCase):
    def test_splits_new_and_sorted_songs_and_skips_streams(self):
        songs = [
            song("new", analysed=0, data_path=""),
            song("sorted", analysed=74, data_path=""),
            song("ok"),
            song("stream", path="/v4/catalog/tracks/1/", analysed=0, data_path=""),
        ]

        new, already_sorted = find_unanalysed(songs, sorted_ids={"sorted", "ok"})

        self.assertEqual([c.ID for c in new], ["new"])
        self.assertEqual([c.ID for c in already_sorted], ["sorted"])

    def test_keeps_order_and_ignores_duplicates(self):
        songs = [song("b", analysed=0), song("a", analysed=0), song("b", analysed=0)]

        new, already_sorted = find_unanalysed(songs, sorted_ids=set())

        self.assertEqual([c.ID for c in new], ["b", "a"])
        self.assertEqual(already_sorted, [])


if __name__ == "__main__":
    unittest.main()
