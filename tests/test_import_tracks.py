"""Tests für die Dateiauswahl in import_tracks.py (ohne Rekordbox-Datenbank)."""
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

import import_tracks
from import_tracks import KNOWN_NAME, KNOWN_PATH, Library, find_audio_files, target_path


class TargetPathTest(unittest.TestCase):
    def test_only_flac_becomes_aiff(self):
        self.assertEqual(target_path(Path("/m/Song.flac")), Path("/m/Song.aiff"))
        self.assertEqual(target_path(Path("/m/Song.FLAC")), Path("/m/Song.aiff"))

    def test_other_formats_stay(self):
        for name in ("Song.wav", "Song.mp3", "Song.m4a", "Song.aiff", "Song.aif"):
            self.assertEqual(target_path(Path("/m") / name), Path("/m") / name)


class FindAudioFilesTest(unittest.TestCase):
    def test_finds_audio_recursively_without_backup_and_helper_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backup = root / "FLAC-Originale"
            for name in ("b.flac", "a.mp3", "sub/c.wav", "._a.mp3", "cover.jpg", "x.aiff.part",
                         "FLAC-Originale/old.flac"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(b"")

            with mock.patch.object(import_tracks, "BACKUP_DIR", backup):
                found = find_audio_files(root)

            self.assertEqual([p.relative_to(root).as_posix() for p in found], ["a.mp3", "b.flac", "sub/c.wav"])


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.library = Library(paths={"/music/Sorted/Song A.aiff", "/music/Old/Song B.flac"},
                               stems={"song a", "song b"})

    def test_same_path_is_known(self):
        self.assertEqual(self.library.status(Path("/music/Old/Song B.flac")), KNOWN_PATH)

    def test_flac_whose_aiff_is_in_rekordbox_is_known(self):
        self.assertEqual(self.library.status(Path("/music/Sorted/Song A.flac")), KNOWN_PATH)

    def test_same_name_in_other_folder_is_known(self):
        self.assertEqual(self.library.status(Path("/Downloads/SONG A.flac")), KNOWN_NAME)

    def test_umlauts_match_regardless_of_unicode_form(self):
        library = Library(paths={"/music/FÄT TONY.aiff"}, stems={"fät tony"})   # NFC wie in Rekordbox
        decomposed = unicodedata.normalize("NFD", "/music/FÄT TONY.aiff")      # NFD wie von macOS

        self.assertEqual(library.status(Path(decomposed)), KNOWN_PATH)
        self.assertEqual(library.status(Path(unicodedata.normalize("NFD", "/x/Fät Tony.flac"))), KNOWN_NAME)

    def test_new_song_is_unknown(self):
        self.assertIsNone(self.library.status(Path("/Downloads/Song C.flac")))

    def test_added_song_is_known_afterwards(self):
        self.library.add(Path("/Downloads/Song C.aiff"))

        self.assertEqual(self.library.status(Path("/Downloads/Song C.flac")), KNOWN_PATH)

    def test_leftover_flac_only_when_rekordbox_points_to_aiff(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "Song.aiff").write_bytes(b"")
            library = Library(paths={(folder / "Song.aiff").as_posix()}, stems={"song"})
            flac_in_db = Library(paths={(folder / "Song.flac").as_posix(), (folder / "Song.aiff").as_posix()},
                                 stems={"song"})

            self.assertTrue(library.is_leftover_original(folder / "Song.flac"))
            self.assertFalse(flac_in_db.is_leftover_original(folder / "Song.flac"))


class UnlistedTest(unittest.TestCase):
    """Songs, die schon in der Rekordbox-Sammlung sind (z. B. direkt hineingezogen), aber nicht in 'All'."""

    def setUp(self):
        self.library = Library(
            paths={"/music/In All.wav", "/music/Only Collection.wav", "/music/Song.aiff"},
            stems={"in all", "only collection", "song"},
            ids={"/music/In All.wav": "1", "/music/Only Collection.wav": "2", "/music/Song.aiff": "3"},
            listed={"/music/In All.wav"},
        )

    def test_song_in_collection_but_not_in_all_returns_its_content_id(self):
        self.assertEqual(self.library.unlisted_content_id(Path("/music/Only Collection.wav")), "2")

    def test_song_already_in_all_is_not_unlisted(self):
        self.assertIsNone(self.library.unlisted_content_id(Path("/music/In All.wav")))

    def test_flac_whose_aiff_is_only_in_collection_points_to_the_aiff(self):
        self.assertEqual(self.library.unlisted_content_id(Path("/music/Song.flac")), "3")

    def test_unknown_song_is_not_unlisted(self):
        self.assertIsNone(self.library.unlisted_content_id(Path("/Downloads/New.wav")))

    def test_same_name_in_other_folder_is_not_unlisted(self):
        self.assertIsNone(self.library.unlisted_content_id(Path("/Downloads/Only Collection.wav")))

    def test_unicode_form_does_not_matter(self):
        library = Library(paths={"/music/FÄT.wav"}, stems={"fät"}, ids={"/music/FÄT.wav": "9"})

        self.assertEqual(library.unlisted_content_id(Path(unicodedata.normalize("NFD", "/music/FÄT.wav"))), "9")

    def test_song_is_listed_after_linking(self):
        self.library.mark_listed(Path("/music/Only Collection.wav"))

        self.assertIsNone(self.library.unlisted_content_id(Path("/music/Only Collection.wav")))


if __name__ == "__main__":
    unittest.main()
