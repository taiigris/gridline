"""Tests für die Export-Prüfung (XDJ-RX3) in check_export.py – echte Dateien, keine Rekordbox-Datenbank."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mutagen import id3
from mutagen.wave import WAVE

import check_export
from audio_convert import read_tags, run_afconvert, to_cdj_aiff
from check_export import check_file, find_problems, target_format
from tests.test_audio_convert import write_sine_wav


def convert_wav(source: Path, target: Path, data_format: str) -> Path:
    run_afconvert("-f", "WAVE", "-d", data_format, str(source), str(target))
    return target


class CheckFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.wav16 = self.folder / "Song16.wav"
        write_sine_wav(self.wav16)

    def tearDown(self):
        self.tmp.cleanup()

    def test_16_and_24_bit_files_are_fine(self):
        wav24 = convert_wav(self.wav16, self.folder / "Song24.wav", "LEI24")
        aiff = self.folder / "Song.aiff"
        run_afconvert("-f", "AIFF", "-d", "BEI24", str(self.wav16), str(aiff))

        for path in (self.wav16, wav24, aiff):
            self.assertIsNone(check_file(path), path.name)

    def test_32_bit_float_wav_is_a_fixable_problem(self):
        wav32 = convert_wav(self.wav16, self.folder / "Float.wav", "LEF32")

        problem = check_file(wav32)

        self.assertIsNotNone(problem)
        self.assertTrue(problem.fixable)
        self.assertIn("32 Bit", problem.reason)

    def test_unsupported_sample_rate_is_a_fixable_problem(self):
        wav96 = convert_wav(self.wav16, self.folder / "HiRes.wav", "LEI24@96000")

        problem = check_file(wav96)

        self.assertTrue(problem.fixable)
        self.assertIn("96000 Hz", problem.reason)

    def test_missing_file_is_not_fixable(self):
        problem = check_file(self.folder / "Weg.wav")

        self.assertFalse(problem.fixable)
        self.assertIn("fehlt", problem.reason)

    def test_unreadable_file_is_not_fixable(self):
        broken = self.folder / "Kaputt.wav"
        broken.write_bytes(b"kein Audio")

        problem = check_file(broken)

        self.assertFalse(problem.fixable)
        self.assertIn("nicht lesbar", problem.reason)

    def test_file_too_large_for_fat32_is_not_fixable(self):
        with mock.patch.object(check_export, "MAX_FILE_SIZE", 10):
            problem = check_file(self.wav16)

        self.assertFalse(problem.fixable)
        self.assertIn("4 GB", problem.reason)


class FindProblemsTest(unittest.TestCase):
    def test_reports_each_file_once_with_all_its_entries_and_skips_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "Weg.wav")
            songs = [
                SimpleNamespace(ID="1", FolderPath=missing),
                SimpleNamespace(ID="2", FolderPath=missing),
                SimpleNamespace(ID="1", FolderPath=missing),
                SimpleNamespace(ID="3", FolderPath="/v4/catalog/tracks/1/"),
            ]

            problems = find_problems(songs)

        self.assertEqual(len(problems), 1)
        path, contents, problem = problems[0]
        self.assertEqual((str(path), [c.ID for c in contents]), (missing, ["1", "2"]))
        self.assertFalse(problem.fixable)


class TargetFormatTest(unittest.TestCase):
    def test_keeps_supported_sample_rate_and_uses_24_bit(self):
        self.assertEqual(target_format(44100), (24, 44100))
        self.assertEqual(target_format(48000), (24, 48000))

    def test_resamples_unsupported_rates_to_48k(self):
        self.assertEqual(target_format(96000), (24, 48000))
        self.assertEqual(target_format(32000), (24, 48000))


class ToCdjAiffTest(unittest.TestCase):
    """Die Umwandlung, mit der check_export.py behebbare Songs repariert."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        source = self.folder / "source.wav"
        write_sine_wav(source)
        self.float_wav = convert_wav(source, self.folder / "Song.wav", "LEF32")

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_24_bit_aiff_with_same_length_and_tags(self):
        audio = WAVE(self.float_wav)
        audio.add_tags()
        audio.tags.add(id3.TIT2(encoding=id3.Encoding.UTF8, text=["Float Song"]))
        audio.save()

        aiff = to_cdj_aiff(self.float_wav, 24, 44100)

        self.assertEqual(aiff, self.folder / "Song.aiff")
        tags, original = read_tags(aiff), read_tags(self.float_wav)
        self.assertEqual((tags.bit_depth, tags.sample_rate), (24, 44100))
        self.assertEqual(tags.title, "Float Song")
        self.assertEqual(tags.length_s, original.length_s)
        self.assertIsNone(check_file(aiff))
        self.assertFalse((self.folder / "Song.aiff.part").exists())

    def test_resamples_to_target_rate(self):
        aiff = to_cdj_aiff(self.float_wav, 24, 48000)

        self.assertEqual(read_tags(aiff).sample_rate, 48000)

    def test_never_overwrites_an_existing_aiff(self):
        existing = self.folder / "Song.aiff"
        existing.write_bytes(b"andere Datei")

        with self.assertRaises(RuntimeError):
            to_cdj_aiff(self.float_wav, 24, 44100)
        self.assertEqual(existing.read_bytes(), b"andere Datei")


if __name__ == "__main__":
    unittest.main()
