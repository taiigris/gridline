"""Tests für die Planung in hot_cue_loops_to_memory.py (ohne Rekordbox-Datenbank)."""
import unittest
from types import SimpleNamespace

from hot_cue_loops_to_memory import describe_change, is_hot_cue_loop, plan_song, song_entry, without_songs


def cue(kind, in_ms, out_ms=-1, active=None, name=""):
    return SimpleNamespace(Kind=kind, InMsec=in_ms, OutMsec=out_ms, ActiveLoop=active, Comment=name)


class IsHotCueLoopTest(unittest.TestCase):
    def test_hot_cue_with_loop_end(self):
        self.assertTrue(is_hot_cue_loop(cue(1, 1000, 5000)))

    def test_plain_hot_cue_memory_cue_and_memory_loop_are_not(self):
        for other in (cue(1, 1000), cue(1, 1000, None), cue(0, 1000), cue(0, 1000, 5000)):
            self.assertFalse(is_hot_cue_loop(other), other)


class PlanSongTest(unittest.TestCase):
    def test_song_without_hot_cue_loops_needs_nothing(self):
        cues = [cue(1, 100), cue(2, 30000), cue(0, 5000, 9000)]

        self.assertEqual(plan_song(cues), [])

    def test_single_hot_cue_loop_becomes_active_memory_loop(self):
        loop = cue(1, 147738, 162508)

        changes = plan_song([cue(2, 100), loop])

        self.assertEqual(len(changes), 1)
        self.assertIs(changes[0].cue, loop)
        self.assertIsNone(changes[0].duplicate)
        self.assertTrue(changes[0].activate)

    def test_only_one_active_loop_per_song_earliest_wins(self):
        late, early = cue(6, 90000, 95000), cue(2, 30000, 32000)

        changes = plan_song([late, early])

        self.assertEqual([c.cue for c in changes], [early, late])
        self.assertEqual([c.activate for c in changes], [True, False])

    def test_loop_already_marked_active_in_rekordbox_wins(self):
        early, marked = cue(1, 30000, 32000, active=0), cue(6, 90000, 95000, active=1)

        changes = plan_song([early, marked])

        self.assertEqual({id(c.cue): c.activate for c in changes}, {id(early): False, id(marked): True})

    def test_existing_active_memory_loop_stays_the_only_active_one(self):
        memory = cue(0, 60000, 64000, active=1)

        changes = plan_song([memory, cue(1, 30000, 32000, active=1)])

        self.assertFalse(changes[0].activate)

    def test_existing_memory_loop_at_same_place_is_reused(self):
        memory = cue(0, 30002, 31998, active=0)
        hot = cue(1, 30000, 32000)

        changes = plan_song([memory, hot])

        self.assertIs(changes[0].duplicate, memory)
        self.assertTrue(changes[0].activate)

    def test_memory_loop_with_different_length_is_no_duplicate(self):
        changes = plan_song([cue(0, 30000, 40000), cue(1, 30000, 32000)])

        self.assertIsNone(changes[0].duplicate)

    def test_two_hot_cues_with_same_loop_give_one_memory_loop(self):
        first, second = cue(1, 30000, 32000), cue(2, 30000, 32000)

        changes = plan_song([first, second])

        self.assertIsNone(changes[0].duplicate)
        self.assertIs(changes[1].duplicate, first)
        self.assertEqual([c.activate for c in changes], [True, False])

    def test_does_not_modify_the_cues(self):
        loop = cue(1, 30000, 32000, active=0)

        plan_song([loop])

        self.assertEqual((loop.Kind, loop.ActiveLoop), (1, 0))


class DescribeChangeTest(unittest.TestCase):
    def test_active_conversion(self):
        changes = plan_song([cue(1, 147738, 162508, name="Break")])

        self.assertEqual(describe_change(changes[0]),
                         "Hot Cue A „Break“ 147.7–162.5 s ➔ Memory-Loop (Active Loop)")

    def test_duplicate(self):
        changes = plan_song([cue(0, 30000, 32000), cue(2, 30000, 32000)])

        self.assertEqual(describe_change(changes[0]),
                         "Hot Cue B 30.0–32.0 s ➔ Memory-Loop gibt es schon, Hot Cue entfällt (Active Loop)")


class WithoutSongsTest(unittest.TestCase):
    def test_skipped_songs_are_left_out(self):
        plans = {"1": ["a"], "2": ["b"], "3": ["c"]}

        self.assertEqual(without_songs(plans, {"2", "99"}), {"1": ["a"], "3": ["c"]})

    def test_nothing_skipped_keeps_all_and_does_not_modify_input(self):
        plans = {"1": ["a"]}

        result = without_songs(plans, set())

        self.assertEqual(result, plans)
        self.assertIsNot(result, plans)


class SongEntryTest(unittest.TestCase):
    def test_entry_has_id_label_and_loop_descriptions(self):
        changes = plan_song([cue(1, 147738, 162508, name="Break")])

        entry = song_entry(42, "Artist – Title", changes)

        self.assertEqual(entry, {
            "id": "42",
            "label": "Artist – Title",
            "loops": ["Hot Cue A „Break“ 147.7–162.5 s ➔ Memory-Loop (Active Loop)"],
        })


if __name__ == "__main__":
    unittest.main()
