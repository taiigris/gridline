"""Tests für die Cue-Auswahl in auto_hot_cues.py (ohne Rekordbox-Datenbank)."""
import argparse
import unittest
from pathlib import Path
from types import SimpleNamespace

import update_tracks

from auto_hot_cues import (
    HOT_CUE_SLOTS,
    anlz_cue_count,
    beat_ms,
    choose_cues,
    phrase_points,
    phrase_role,
    plan_last_drop,
)

HIGH, MID, LOW = 1, 2, 3


class PhraseRoleTest(unittest.TestCase):
    def test_high_mood(self):
        roles = [phrase_role(HIGH, kind) for kind in (1, 2, 3, 5, 6)]
        self.assertEqual(roles, ["intro", "build", "break", "drop", "outro"])

    def test_mid_and_low_mood(self):
        for mood in (MID, LOW):
            self.assertEqual(phrase_role(mood, 1), "intro")
            self.assertEqual(phrase_role(mood, 4), "verse")
            self.assertEqual(phrase_role(mood, 8), "break")
            self.assertEqual(phrase_role(mood, 9), "drop")
            self.assertEqual(phrase_role(mood, 10), "outro")

    def test_unknown_values(self):
        self.assertIsNone(phrase_role(HIGH, 4))
        self.assertIsNone(phrase_role(99, 1))


class ChooseCuesTest(unittest.TestCase):
    def test_break_before_drop_gives_four_cues_in_order(self):
        # echtes Beispiel: Intro, Up, Up, Up, Down, Up, Chorus, Chorus, Outro
        phrases = [(1, 1), (6, 2), (38, 2), (70, 2), (134, 3), (166, 2), (170, 5), (266, 5), (298, 6)]

        cues = choose_cues(phrases, HIGH)

        self.assertEqual(cues, [("Intro", 1), ("Break", 134), ("Drop", 170), ("Outro", 298)])

    def test_prefers_break_after_first_drop(self):
        phrases = [(1, 1), (33, 3), (65, 5), (129, 3), (161, 5), (225, 6)]

        cues = choose_cues(phrases, HIGH)

        self.assertEqual(cues, [("Intro", 1), ("Drop", 65), ("Break", 129), ("Last Drop", 161), ("Outro", 225)])

    def test_last_drop_without_outro(self):
        phrases = [(1, 1), (65, 5), (129, 3), (161, 5)]

        cues = choose_cues(phrases, HIGH)

        self.assertEqual(cues, [("Intro", 1), ("Drop", 65), ("Break", 129), ("Last Drop", 161)])

    def test_last_drop_is_start_of_last_drop_block(self):
        # drei Drop-Blöcke; der letzte besteht aus zwei Chorus-Phrasen (257, 289)
        phrases = [(1, 1), (33, 5), (97, 3), (129, 5), (193, 3), (257, 5), (289, 5), (321, 6)]

        cues = choose_cues(phrases, HIGH)

        self.assertIn(("Last Drop", 257), cues)
        self.assertEqual(len(cues), 5)

    def test_single_drop_block_gives_no_extra_last_drop(self):
        phrases = [(1, 1), (33, 3), (65, 5), (97, 5), (129, 6)]

        cues = choose_cues(phrases, HIGH)

        self.assertEqual(cues, [("Intro", 1), ("Break", 33), ("Drop", 65), ("Outro", 129)])

    def test_mid_mood_last_drop(self):
        phrases = [(1, 1), (33, 2), (65, 9), (129, 8), (161, 9), (225, 10)]

        cues = choose_cues(phrases, MID)

        self.assertEqual(cues, [("Intro", 1), ("Drop", 65), ("Break", 129), ("Last Drop", 161), ("Outro", 225)])

    def test_first_phrase_without_intro_is_called_start(self):
        phrases = [(1, 2), (33, 5), (97, 6)]

        self.assertEqual(choose_cues(phrases, HIGH), [("Start", 1), ("Drop", 33), ("Outro", 97)])

    def test_too_few_important_points_gives_no_cues(self):
        self.assertEqual(choose_cues([(1, 1), (33, 2)], HIGH), [])
        self.assertEqual(choose_cues([], HIGH), [])

    def test_never_more_cues_than_slots(self):
        phrases = [(1, 1), (33, 3), (65, 5), (129, 3), (161, 5), (225, 6)]

        self.assertLessEqual(len(choose_cues(phrases, HIGH)), len(HOT_CUE_SLOTS))


class PhrasePointsTest(unittest.TestCase):
    def test_includes_last_drop_and_legacy_drop_2(self):
        phrases = [(1, 1), (33, 5), (97, 3), (129, 5), (193, 3), (257, 5), (321, 6)]

        points = phrase_points(phrases, HIGH)

        self.assertEqual(points, {"Intro": 1, "Drop": 33, "Break": 97, "Last Drop": 257, "Drop 2": 129, "Outro": 321})

    def test_choose_cues_ignores_legacy_drop_2(self):
        phrases = [(1, 1), (33, 5), (97, 3), (129, 5), (193, 3), (257, 5), (321, 6)]

        self.assertNotIn("Drop 2", [name for name, _ in choose_cues(phrases, HIGH)])


def cue(kind, name, in_ms, out_ms=-1, color=-1):
    return SimpleNamespace(Kind=kind, Comment=name, InMsec=in_ms, OutMsec=out_ms, Color=color)


class PlanLastDropTest(unittest.TestCase):
    POINTS = {"Intro": 100, "Drop": 30000, "Break": 60000, "Last Drop": 90000, "Drop 2": 75000, "Outro": 120000}
    AUTO_CUES = [cue(1, "Intro", 100), cue(2, "Drop", 30000), cue(3, "Break", 60000), cue(5, "Outro", 120000)]

    def test_adds_last_drop_on_first_free_slot(self):
        self.assertEqual(plan_last_drop(self.AUTO_CUES, self.POINTS), ((6, 90000), None))

    def test_tolerates_tiny_rounding_differences(self):
        cues = [cue(1, "Intro", 103), *self.AUTO_CUES[1:]]

        self.assertEqual(plan_last_drop(cues, self.POINTS)[0], (6, 90000))

    def test_moved_cue_means_hands_off(self):
        cues = [cue(1, "Intro", 2000), *self.AUTO_CUES[1:]]

        self.assertIsNone(plan_last_drop(cues, self.POINTS)[0])

    def test_renamed_recoloured_or_looped_cue_means_hands_off(self):
        for changed in (cue(2, "Mein Drop", 30000), cue(2, "Drop", 30000, color=3), cue(2, "Drop", 30000, out_ms=32000)):
            cues = [self.AUTO_CUES[0], changed, *self.AUTO_CUES[2:]]

            self.assertIsNone(plan_last_drop(cues, self.POINTS)[0], changed)

    def test_memory_cue_means_hands_off(self):
        self.assertIsNone(plan_last_drop([*self.AUTO_CUES, cue(0, None, 5000)], self.POINTS)[0])

    def test_nothing_to_add_when_last_drop_already_there(self):
        cues = [*self.AUTO_CUES, cue(6, "Last Drop", 90000)]

        self.assertIsNone(plan_last_drop(cues, self.POINTS)[0])

    def test_nothing_to_add_when_drop_2_already_is_last_drop(self):
        points = {**self.POINTS, "Drop 2": 90000}
        cues = [*self.AUTO_CUES[:3], cue(5, "Drop 2", 90000)]

        self.assertIsNone(plan_last_drop(cues, points)[0])

    def test_no_last_drop_with_single_drop(self):
        points = {name: ms for name, ms in self.POINTS.items() if name not in ("Last Drop", "Drop 2")}

        self.assertIsNone(plan_last_drop(self.AUTO_CUES, points)[0])


class BeatMsTest(unittest.TestCase):
    def test_beat_numbers_start_at_one(self):
        times = [0.25, 0.75, 1.25]

        self.assertEqual(beat_ms(1, times), 250)
        self.assertEqual(beat_ms(3, times), 1250)

    def test_beat_outside_grid_is_none(self):
        self.assertIsNone(beat_ms(0, [0.5]))
        self.assertIsNone(beat_ms(2, [0.5]))


class AnlzCueCountTest(unittest.TestCase):
    @staticmethod
    def anlz(*counts_by_tag):
        tags = [SimpleNamespace(type=tag, struct=SimpleNamespace(content=SimpleNamespace(count=count)))
                for tag, count in counts_by_tag]
        return SimpleNamespace(tags=tags)

    def test_counts_cues_in_pcob_and_pco2(self):
        files = [self.anlz(("PQTZ", 9), ("PCOB", 0), ("PCOB", 2)), self.anlz(("PCO2", 1))]

        self.assertEqual(anlz_cue_count(files), 3)

    def test_empty_cue_tags(self):
        self.assertEqual(anlz_cue_count([self.anlz(("PCOB", 0), ("PCO2", 0))]), 0)


class NotPartOfUpdateTest(unittest.TestCase):
    def test_update_tracks_never_sets_hot_cues(self):
        for dry_run in (False, True):
            args = argparse.Namespace(quelle=Path("/x"), dry_run=dry_run, neu_leeren=True)

            scripts = [command[0] for _, command in update_tracks.build_steps(args)]

            self.assertNotIn("auto_hot_cues.py", scripts)


if __name__ == "__main__":
    unittest.main()
