"""Tests für audio_convert.py (nutzt das in macOS eingebaute afconvert)."""
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from mutagen.flac import FLAC, Picture

import audio_convert
from audio_convert import first_number, pcm_md5, read_tags, run_afconvert, to_aiff

SAMPLE_RATE = 44100


def write_sine_wav(path: Path, seconds: float = 0.5) -> None:
    frames = b"".join(
        struct.pack("<hh", value, value)
        for value in (int(12000 * math.sin(2 * math.pi * 440 * i / SAMPLE_RATE))
                      for i in range(int(SAMPLE_RATE * seconds)))
    )
    with wave.open(str(path), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(frames)


def make_tagged_flac(folder: Path) -> Path:
    wav = folder / "source.wav"
    flac = folder / "Song.flac"
    write_sine_wav(wav)
    run_afconvert("-f", "flac", "-d", "flac", str(wav), str(flac))
    audio = FLAC(flac)
    audio.update({"title": "Test Song (Extended Mix)", "artist": "Test Artist", "genre": "Tech House",
                  "bpm": "128", "date": "2026-01-23", "label": "Test Label"})
    picture = Picture()
    picture.type, picture.mime, picture.data = 3, "image/jpeg", b"\xff\xd8fakejpeg"
    audio.add_picture(picture)
    audio.save()
    return flac


class FirstNumberTest(unittest.TestCase):
    def test_reads_integer_decimal_date_and_fraction(self):
        self.assertEqual(first_number("128"), 128)
        self.assertEqual(first_number("127,98"), 127.98)
        self.assertEqual(first_number("2026-01-23"), 2026)
        self.assertEqual(first_number("3/12"), 3)

    def test_returns_zero_without_number(self):
        self.assertEqual(first_number(""), 0)
        self.assertEqual(first_number("unbekannt"), 0)


class ToAiffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_converts_flac_losslessly_with_tags_and_cover(self):
        flac = make_tagged_flac(self.folder)

        aiff = to_aiff(flac, 16)

        self.assertEqual(aiff, self.folder / "Song.aiff")
        self.assertEqual(pcm_md5(aiff, 16), pcm_md5(flac, 16))
        tags = read_tags(aiff)
        self.assertEqual((tags.title, tags.artist, tags.genre, tags.label), (
            "Test Song (Extended Mix)", "Test Artist", "Tech House", "Test Label"))
        self.assertEqual((tags.bpm, tags.year, tags.sample_rate, tags.bit_depth, tags.bit_rate),
                         (128, 2026, SAMPLE_RATE, 16, 1411))
        self.assertIn("APIC:", {key.split(":")[0] + ":" for key in audio_convert.AIFF(aiff).tags.keys()})
        self.assertFalse((self.folder / "Song.aiff.part").exists())

    def test_rejects_unsupported_bit_depth(self):
        flac = make_tagged_flac(self.folder)

        with self.assertRaises(RuntimeError):
            to_aiff(flac, 32)

    def test_reuses_existing_aiff_from_aborted_run(self):
        flac = make_tagged_flac(self.folder)
        existing = self.folder / "Song.aiff"
        existing.write_bytes(b"schon da")

        self.assertEqual(to_aiff(flac, 16), existing)
        self.assertEqual(existing.read_bytes(), b"schon da")

    def test_title_falls_back_to_file_name(self):
        wav = self.folder / "Ohne Tags.wav"
        write_sine_wav(wav)

        self.assertEqual(read_tags(wav).title, "Ohne Tags")


class BackupTest(unittest.TestCase):
    def test_moves_original_with_folder_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, backup = Path(tmp) / "home", Path(tmp) / "backup"
            original = home / "Downloads" / "Song.flac"
            original.parent.mkdir(parents=True)
            original.write_bytes(b"audio")

            with mock.patch.object(Path, "home", return_value=home), \
                    mock.patch.object(audio_convert, "BACKUP_DIR", backup):
                moved = audio_convert.move_to_backup(original)

            self.assertEqual(moved, backup / "Downloads" / "Song.flac")
            self.assertFalse(original.exists())
            self.assertEqual(moved.read_bytes(), b"audio")


if __name__ == "__main__":
    unittest.main()
