import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from fix_beatgrid import (
    ALIGNED,
    CHECK_MANUALLY,
    SHIFTED,
    TOO_EARLY,
    UNCLEAR,
    GridCheck,
    GridPlan,
    apply_plan,
    measure_grid,
    read_bands,
    read_beat_times,
    shift_grid_bytes,
    split_cues,
    write_shifted_files,
)

FRAMES_PER_SECOND = 150
BEAT_S = 0.48  # 125 BPM
BEATS = 256


def grid(first_s: float = 0.5, beats: int = BEATS) -> np.ndarray:
    return first_s + np.arange(beats) * BEAT_S


def loudness(kicks: np.ndarray) -> np.ndarray:
    """Lautstärke-Verlauf mit hartem Anschlag und Ausklang an jedem Kick."""
    seconds = np.arange(int((kicks[-1] + 2) * FRAMES_PER_SECOND)) / FRAMES_PER_SECOND
    last = np.searchsorted(kicks, seconds, side="right") - 1
    since = np.where(last >= 0, seconds - kicks[np.maximum(last, 0)], np.inf)
    return 80 * np.exp(-since / 0.08)


def kick_waveform(kicks: np.ndarray) -> np.ndarray:
    """Kick in allen drei Bändern (Bass, Mitten, Höhen)."""
    return np.column_stack([loudness(kicks)] * 3)


def offbeat_waveform(beats: np.ndarray, bass_on_beat: float) -> np.ndarray:
    """Laute Offbeat-Hi-Hat; Bass auf dem Beat in der angegebenen Stärke, auf dem Offbeat mit 1."""
    offbeat = loudness(beats + BEAT_S / 2)
    on_beat = np.resize(loudness(beats), len(offbeat))
    bass = on_beat * bass_on_beat + (0 if bass_on_beat >= 1 else offbeat)
    return np.column_stack([bass, 3 * offbeat, 3 * offbeat])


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

    def test_half_and_quarter_beat_offsets_are_corrected_when_no_kick_is_on_the_grid(self):
        for part in (0.5, 0.25, -0.25):
            with self.subTest(part=part):
                result = measure_grid(kick_waveform(grid()), grid() + part * BEAT_S)
                self.assertEqual(result.status, SHIFTED)
                moved = (part * BEAT_S * 1000 + result.shift_ms) % (BEAT_S * 1000)
                self.assertLess(min(moved, BEAT_S * 1000 - moved), 7)

    def test_loud_offbeat_hihat_does_not_move_a_correct_grid(self):
        self.assertEqual(measure_grid(offbeat_waveform(grid(), bass_on_beat=1), grid()).status, ALIGNED)

    def test_ambiguous_bass_is_only_reported(self):
        self.assertEqual(measure_grid(offbeat_waveform(grid(), bass_on_beat=0.4), grid()).status, CHECK_MANUALLY)

    def test_half_beat_never_moves_before_the_song_start(self):
        result = measure_grid(kick_waveform(grid(0.26)), grid(0.02))
        self.assertEqual(result.status, SHIFTED)
        self.assertAlmostEqual(result.shift_ms, 240, delta=7)

    def test_quarter_beat_before_the_song_start_is_reported(self):
        self.assertEqual(measure_grid(kick_waveform(grid(0.38)), grid(0.02)).status, TOO_EARLY)

    def test_drifting_grid_is_not_shifted(self):
        drifting = 0.5 + np.arange(BEATS) * (BEAT_S + 0.001)
        self.assertEqual(measure_grid(kick_waveform(grid()), drifting).status, UNCLEAR)

    def test_silence_short_songs_and_missing_waveform_are_unclear(self):
        self.assertEqual(measure_grid(np.zeros((20_000, 3)), grid()).status, UNCLEAR)
        self.assertEqual(measure_grid(kick_waveform(grid(beats=16)), grid(beats=16)).status, UNCLEAR)
        self.assertEqual(measure_grid(np.zeros((0, 3)), grid()).status, UNCLEAR)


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


class ReadFileTests(unittest.TestCase):
    def test_reads_beat_times_and_waveform_bands(self):
        wave = anlz(tag(b"PWV7", struct.pack(">III", 3, 2, 0), bytes([1, 2, 3, 4, 5, 6])))

        self.assertEqual(read_beat_times(dat_file([100, 580])).tolist(), [0.1, 0.58])
        self.assertEqual(read_bands(wave).tolist(), [[1, 2, 3], [4, 5, 6]])
        self.assertEqual(len(read_bands(dat_file([100]))), 0)


def cue(name: str, in_ms: int, kind: int = 1, color: int = -1) -> SimpleNamespace:
    return SimpleNamespace(Comment=name, InMsec=in_ms, InFrame=0, OutMsec=-1, Kind=kind, Color=color, updated_at=None)


class CueTests(unittest.TestCase):
    def test_only_untouched_gridline_cues_move(self):
        phrases = (1, [(1, 1), (33, 5), (65, 3), (97, 6)])
        beat_times = grid(0.1)
        intro, drop = cue("Intro", 100), cue("Drop", round(beat_times[32] * 1000), kind=2)
        own = [cue("Mein Cue", 100), cue("Drop", 20_000), cue("Intro", 100, color=5)]

        self.assertEqual(split_cues([intro, drop, *own], phrases, beat_times), ((intro, drop), 3))
        self.assertEqual(split_cues([intro], None, beat_times), ((), 1))


class ApplyPlanTests(WriteShiftedFilesTests):
    def plan(self, *cues) -> GridPlan:
        return GridPlan(None, GridCheck(SHIFTED, -20), (self.dat, self.ext), cues)

    def test_moves_grid_and_cues_together(self):
        db, intro = Mock(), cue("Intro", 100)
        apply_plan(db, self.plan(intro), self.root / "backup")

        self.assertEqual((intro.InMsec, intro.InFrame), (80, 12))
        self.assertEqual(self.dat.read_bytes(), dat_file([80, 560]))
        db.commit.assert_called_once()

    def test_restores_the_grid_when_the_database_cannot_be_written(self):
        db = Mock()
        db.commit.side_effect = RuntimeError("Rekordbox is running")

        with self.assertRaises(RuntimeError):
            apply_plan(db, self.plan(cue("Intro", 100)), self.root / "backup")

        self.assertEqual(self.dat.read_bytes(), dat_file([100, 580]))
        self.assertEqual(self.ext.read_bytes(), ext_file(100, 580))
        db.rollback.assert_called_once()


if __name__ == "__main__":
    unittest.main()
