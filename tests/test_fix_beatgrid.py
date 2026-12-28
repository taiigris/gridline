import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from fix_beatgrid import (
    ALIGNED,
    CHECK_MANUALLY,
    SHIFTED,
    UNCLEAR,
    measure_grid,
    shift_grid_bytes,
    write_shifted_files,
)

FRAMES_PER_SECOND = 150
BEAT_S = 0.48  # 125 BPM
BEATS = 256


def grid(first_s: float = 0.5, beats: int = BEATS) -> np.ndarray:
    return first_s + np.arange(beats) * BEAT_S


def kick_waveform(kicks: np.ndarray) -> np.ndarray:
    """Lautstärke-Verlauf mit hartem Anschlag und Ausklang an jedem Kick."""
    seconds = np.arange(int((kicks[-1] + 2) * FRAMES_PER_SECOND)) / FRAMES_PER_SECOND
    last = np.searchsorted(kicks, seconds, side="right") - 1
    since = np.where(last >= 0, seconds - kicks[np.maximum(last, 0)], np.inf)
    return 200 * np.exp(-since / 0.08)


def tag(name: bytes, header: bytes, body: bytes) -> bytes:
    len_header = 12 + len(header)
    return name + struct.pack(">II", len_header, len_header + len(body)) + header + body


def anlz(*tags: bytes) -> bytes:
    body = b"".join(tags)
    return b"PMAI" + struct.pack(">II", 28, 28 + len(body)) + bytes(16) + body


def dat_file(times_ms: list[int]) -> bytes:
    entries = b"".join(struct.pack(">HHI", i % 4 + 1, 12500, ms) for i, ms in enumerate(times_ms))
    return anlz(tag(b"PPTH", bytes(4), b"abcd"),
                tag(b"PQTZ", struct.pack(">III", 0, 0x80000, len(times_ms)), entries))


def ext_file(first_ms: int, last_ms: int) -> bytes:
    header = struct.pack(">III", 0, 0x01000002, 0) + struct.pack(">HHIHHI", 1, 12500, first_ms, 4, 12500, last_ms)
    return anlz(tag(b"PQT2", header + struct.pack(">IIII", 2, 7, 0, 0), b"\x00\x6f\x01\x24"),
                tag(b"PSSI", bytes(4), b"phrase"))


class MeasureGridTests(unittest.TestCase):
    def test_grid_on_the_kick_is_aligned(self):
        self.assertEqual(measure_grid(kick_waveform(grid()), grid()).status, ALIGNED)

    def test_late_and_early_grids_are_measured_with_the_right_sign(self):
        for error_ms in (-80, -30, 30, 60):
            with self.subTest(error_ms=error_ms):
                result = measure_grid(kick_waveform(grid()), grid() + error_ms / 1000)
                self.assertEqual(result.status, SHIFTED)
                self.assertAlmostEqual(result.shift_ms, -error_ms, delta=7)

    def test_half_and_quarter_beat_offsets_are_only_reported(self):
        for part in (0.5, 0.25, -0.25):
            with self.subTest(part=part):
                result = measure_grid(kick_waveform(grid()), grid() + part * BEAT_S)
                self.assertEqual(result.status, CHECK_MANUALLY)

    def test_drifting_grid_is_not_shifted(self):
        drifting = 0.5 + np.arange(BEATS) * (BEAT_S + 0.001)
        self.assertEqual(measure_grid(kick_waveform(grid()), drifting).status, UNCLEAR)

    def test_silence_short_songs_and_missing_waveform_are_unclear(self):
        self.assertEqual(measure_grid(np.zeros(20_000), grid()).status, UNCLEAR)
        self.assertEqual(measure_grid(kick_waveform(grid(beats=16)), grid(beats=16)).status, UNCLEAR)
        self.assertEqual(measure_grid(np.zeros(0), grid()).status, UNCLEAR)


class ShiftGridBytesTests(unittest.TestCase):
    def test_moves_every_beat_and_nothing_else(self):
        self.assertEqual(shift_grid_bytes(dat_file([100, 580, 1060]), -34), dat_file([66, 546, 1026]))
        self.assertEqual(shift_grid_bytes(ext_file(100, 1060), 25), ext_file(125, 1085))

    def test_first_beat_never_becomes_negative(self):
        self.assertEqual(shift_grid_bytes(dat_file([10, 490]), -34), dat_file([0, 456]))

    def test_rejects_shift_that_moves_a_beat_far_before_the_start(self):
        with self.assertRaises(ValueError):
            shift_grid_bytes(dat_file([10, 490]), -200)

    def test_rejects_damaged_files(self):
        for data in (b"", b"XXXX" + bytes(40), dat_file([100, 580])[:-4]):
            with self.subTest(data=data[:4]), self.assertRaises(ValueError):
                shift_grid_bytes(data, 10)


class WriteShiftedFilesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.dat, self.ext = self.root / "ANLZ0000.DAT", self.root / "ANLZ0000.EXT"
        self.dat.write_bytes(dat_file([100, 580]))
        self.ext.write_bytes(ext_file(100, 580))

    def test_shifts_both_files_and_keeps_a_backup(self):
        write_shifted_files([self.dat, self.ext], 20, self.root / "backup")

        self.assertEqual(self.dat.read_bytes(), dat_file([120, 600]))
        self.assertEqual(self.ext.read_bytes(), ext_file(120, 600))
        self.assertEqual((self.root / "backup" / "ANLZ0000.DAT").read_bytes(), dat_file([100, 580]))
        self.assertEqual((self.root / "backup" / "ANLZ0000.EXT").read_bytes(), ext_file(100, 580))

    def test_changes_nothing_when_one_file_is_damaged(self):
        self.ext.write_bytes(b"kaputt")

        with self.assertRaises(ValueError):
            write_shifted_files([self.dat, self.ext], 20, self.root / "backup")

        self.assertEqual(self.dat.read_bytes(), dat_file([100, 580]))


if __name__ == "__main__":
    unittest.main()
