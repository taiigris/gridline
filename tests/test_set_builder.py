import unittest

from set_builder import (
    CURVES,
    Candidate,
    PlanRequest,
    key_cost,
    plan_set,
    relative_energies,
    slot_count,
    target_curve,
)


def cand(song_id: str, energy: float, bpm: int = 124, key: str = "8A") -> Candidate:
    return Candidate(id=song_id, energy=energy, bpm=bpm, key=key)


def pool(count: int = 40) -> list[Candidate]:
    """Songs mit Energie 1–10, BPM steigt mit der Energie, Tonarten im Kreis."""
    return [cand(str(i), 1 + 9 * i / (count - 1), bpm=118 + i // 4, key=f"{i % 12 + 1}A") for i in range(count)]


class TargetCurveTests(unittest.TestCase):
    def test_opening_rises_and_closing_falls(self):
        opening = target_curve("opening", 8)
        closing = target_curve("closing", 8)
        self.assertLess(opening[0], opening[-1])
        self.assertGreater(closing[0], closing[-1])

    def test_full_set_peaks_in_the_second_half(self):
        curve = target_curve("full", 20)
        self.assertGreater(curve.index(max(curve)), 10)

    def test_every_curve_stays_within_one_to_ten(self):
        for name in CURVES:
            with self.subTest(name):
                self.assertTrue(all(1 <= value <= 10 for value in target_curve(name, 30)))

    def test_single_slot_curve(self):
        self.assertEqual(len(target_curve("peak", 1)), 1)


class KeyCostTests(unittest.TestCase):
    def test_camelot_neighbours_are_perfect(self):
        for a, b in (("8A", "8A"), ("8A", "9A"), ("8A", "7A"), ("8A", "8B"), ("12A", "1A")):
            with self.subTest(f"{a}->{b}"):
                self.assertEqual(key_cost(a, b), 0)

    def test_far_keys_cost_more_than_energy_boost(self):
        self.assertGreater(key_cost("8A", "3B"), key_cost("8A", "10A"))
        self.assertGreater(key_cost("8A", "10A"), 0)

    def test_unknown_key_is_neutral(self):
        self.assertGreater(key_cost("", "8A"), 0)
        self.assertLess(key_cost("", "8A"), key_cost("8A", "3B"))


class RelativeEnergiesTests(unittest.TestCase):
    def test_pool_is_spread_over_one_to_ten(self):
        energies = relative_energies({"a": 0.2, "b": 0.25, "c": 0.3})
        self.assertEqual((energies["a"], energies["c"]), (1.0, 10.0))
        self.assertAlmostEqual(energies["b"], 5.5)


class SlotCountTests(unittest.TestCase):
    def test_slots_follow_set_length(self):
        self.assertEqual(slot_count(60, 5, pool_size=100), 12)

    def test_slots_are_limited_by_pool(self):
        self.assertEqual(slot_count(120, 4, pool_size=10), 10)

    def test_at_least_two_slots(self):
        self.assertEqual(slot_count(3, 5, pool_size=10), 2)


class PlanSetTests(unittest.TestCase):
    def test_plan_follows_the_curve(self):
        # Arrange
        request = PlanRequest(curve="opening", slots=6)

        # Act
        plan = plan_set(pool(), request)

        # Assert: Energie steigt im Opening
        energies = [s.song.energy for s in plan]
        self.assertLess(energies[0], energies[-1])
        self.assertTrue(all(abs(s.song.energy - s.target) <= 2 for s in plan))

    def test_no_song_is_used_twice(self):
        plan = plan_set(pool(), PlanRequest(curve="full", slots=20))
        ids = [s.song.id for s in plan]
        self.assertEqual(len(ids), len(set(ids)))

    def test_locked_song_stays_in_place(self):
        plan = plan_set(pool(), PlanRequest(curve="peak", slots=8, locked={3: "0"}))
        self.assertEqual(plan[3].song.id, "0")

    def test_excluded_song_is_never_used(self):
        songs = pool()
        first = plan_set(songs, PlanRequest(curve="opening", slots=6))
        excluded = first[2].song.id
        second = plan_set(songs, PlanRequest(curve="opening", slots=6, excluded=frozenset({excluded})))
        self.assertNotIn(excluded, [s.song.id for s in second])

    def test_harmonic_and_smooth_transitions_are_preferred(self):
        # Gleiche Energie, aber nur einer passt in Tonart und Tempo zum Vorgänger
        songs = [cand("start", 5, 124, "8A"), cand("good", 5, 125, "9A"), cand("bad", 5, 132, "2B")]
        plan = plan_set(songs, PlanRequest(curve="flat", slots=2, locked={0: "start"}))
        self.assertEqual(plan[1].song.id, "good")

    def test_alternatives_exclude_songs_in_the_plan(self):
        plan = plan_set(pool(), PlanRequest(curve="peak", slots=5))
        used = {s.song.id for s in plan}
        for slot in plan:
            self.assertTrue(slot.alternatives)
            self.assertFalse({a.id for a in slot.alternatives} & used)

    def test_plan_is_deterministic(self):
        request = PlanRequest(curve="full", slots=12)
        self.assertEqual([s.song.id for s in plan_set(pool(), request)],
                         [s.song.id for s in plan_set(list(reversed(pool())), request)])

    def test_lock_beyond_requested_length_is_kept(self):
        # Set wurde gekürzt, aber Platz 9 ist gesperrt -> Set bleibt lang genug
        plan = plan_set(pool(), PlanRequest(curve="peak", slots=4, locked={9: "5"}))
        self.assertEqual(len(plan), 10)
        self.assertEqual(plan[9].song.id, "5")

    def test_locked_song_is_not_counted_twice(self):
        songs = [cand("a", 2), cand("b", 5)]
        plan = plan_set(songs, PlanRequest(curve="flat", slots=5, locked={0: "a"}))
        self.assertEqual([s.song.id for s in plan], ["a", "b"])

    def test_empty_pool_gives_empty_plan(self):
        self.assertEqual(plan_set([], PlanRequest(curve="peak", slots=5)), [])


if __name__ == "__main__":
    unittest.main()
