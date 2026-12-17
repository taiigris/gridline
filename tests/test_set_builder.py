import unittest

from set_builder import (
    ALTERNATIVE_RESERVE,
    CURVES,
    EDIT_SPACING,
    Candidate,
    PlanRequest,
    BeatGrid,
    PreviewPoints,
    break_point,
    drop_points,
    on_beat_grid,
    song_json,
    snap_to_downbeat,
    key_cost,
    plan_json,
    plan_set,
    preview_points,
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

    def test_half_minutes_per_track(self):
        self.assertEqual(slot_count(90, 4.5, pool_size=100), 20)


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

    def test_each_slot_has_a_reserve_of_alternatives_close_to_its_song(self):
        plan = plan_set(pool(120), PlanRequest(curve="full", slots=10, seed=1))
        used = {s.song.id for s in plan}
        for slot in plan:
            self.assertEqual(len(slot.alternatives), ALTERNATIVE_RESERVE)
            self.assertFalse({a.id for a in slot.alternatives} & used)
            # Die besten Alternativen liegen energetisch nah am Song, den sie ersetzen
            self.assertTrue(all(abs(a.energy - slot.song.energy) <= 1.5 for a in slot.alternatives[:5]))

    def test_alternatives_prefer_the_genre_of_the_song(self):
        songs = [Candidate(id="s", energy=5, genre="tech"), Candidate(id="same", energy=5.2, genre="tech"),
                 Candidate(id="other", energy=5.1, genre="afro")]
        plan = plan_set(songs, PlanRequest(curve="flat", slots=1, locked={0: "s"}))
        self.assertEqual([a.id for a in plan[0].alternatives], ["same", "other"])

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

    def test_same_seed_gives_same_plan(self):
        request = PlanRequest(curve="full", slots=12, seed=7)
        self.assertEqual([s.song.id for s in plan_set(pool(80), request)],
                         [s.song.id for s in plan_set(pool(80), request)])

    def test_new_seed_gives_a_new_plan_that_still_follows_the_curve(self):
        # Arrange
        songs = pool(120)

        # Act
        plans = [plan_set(songs, PlanRequest(curve="full", slots=12, seed=seed)) for seed in range(1, 6)]

        # Assert
        self.assertGreater(len({tuple(s.song.id for s in plan) for plan in plans}), 1)
        for plan in plans:
            self.assertTrue(all(abs(s.song.energy - s.target) <= 2 for s in plan))

    def test_genres_are_mixed_instead_of_played_in_blocks(self):
        # Zwei Genres mit gleicher Energieverteilung -> nie mehr als zwei gleiche hintereinander
        songs = [Candidate(id=f"{genre}{i}", energy=1 + 9 * i / 29, bpm=124, key=f"{i % 12 + 1}A", genre=genre)
                 for genre in ("tech", "bass") for i in range(30)]

        plan = plan_set(songs, PlanRequest(curve="full", slots=16, seed=3))

        genres = [s.song.genre for s in plan]
        self.assertLessEqual(longest_run(genres), 2, genres)
        self.assertTrue(all(abs(s.song.energy - s.target) <= 2 for s in plan))

    def test_energy_curve_wins_over_genre_mix(self):
        # Nur "deep" hat ruhige Songs: ein Opening beginnt trotzdem damit
        songs = [Candidate(id=f"d{i}", energy=1 + i * 0.3, genre="deep") for i in range(10)]
        songs += [Candidate(id=f"t{i}", energy=7 + i * 0.3, genre="tech") for i in range(10)]

        plan = plan_set(songs, PlanRequest(curve="opening", slots=4))

        self.assertEqual([s.song.genre for s in plan[:2]], ["deep", "deep"])

    def test_same_artist_is_not_played_back_to_back(self):
        songs = [Candidate(id="a1", energy=5, artist="Fisher"), Candidate(id="a2", energy=5, artist="FISHER, Chris Lake"),
                 Candidate(id="b", energy=5.3, artist="Mau P")]
        plan = plan_set(songs, PlanRequest(curve="flat", slots=3, locked={0: "a1"}))
        self.assertEqual(plan[1].song.id, "b")

    def test_no_big_energy_jumps_between_neighbours(self):
        # Ziel bleibt gleich: lieber ein leicht höherer Song als ein großer Sprung nach unten
        songs = [cand("start", 5), cand("near", 6.2), cand("far", 3.6)]
        plan = plan_set(songs, PlanRequest(curve="flat", slots=2, locked={0: "start"}))
        self.assertEqual(plan[1].song.id, "near")


class EditPacingTests(unittest.TestCase):
    def test_club_track_beats_an_edit_with_the_same_fit(self):
        songs = [cand("start", 5), Candidate(id="edit", energy=5, is_edit=True), Candidate(id="club", energy=5)]
        plan = plan_set(songs, PlanRequest(curve="flat", slots=2, locked={0: "start"}))
        self.assertEqual(plan[1].song.id, "club")

    def test_edits_are_spread_out_and_a_minority(self):
        # Hälfte der Songs sind Edits, gleich verteilt über die Energie
        songs = [Candidate(id=f"{kind}{i}", energy=1 + 9 * i / 39, bpm=124, key=f"{i % 12 + 1}A",
                           is_edit=kind == "e") for kind in ("e", "c") for i in range(40)]

        plan = plan_set(songs, PlanRequest(curve="full", slots=20, seed=4))

        edits = [i for i, s in enumerate(plan) if s.song.is_edit]
        self.assertLessEqual(len(edits), len(plan) // 3)
        self.assertTrue(all(b - a >= EDIT_SPACING for a, b in zip(edits, edits[1:])), edits)


def longest_run(values: list[str]) -> int:
    best = run = 0
    for index, value in enumerate(values):
        run = run + 1 if index and values[index - 1] == value else 1
        best = max(best, run)
    return best


class KeyMovesTests(unittest.TestCase):
    def test_semitone_boost_and_diagonal_are_acceptable_moves(self):
        self.assertEqual(key_cost("8A", "3A"), key_cost("8A", "10A"))   # +7 = ein Halbton hoch
        self.assertLess(key_cost("8A", "9B"), key_cost("8A", "3B"))     # diagonal


class PreviewPointsTests(unittest.TestCase):
    def test_starts_at_the_drop_mixes_in_at_the_intro_and_out_at_the_outro(self):
        cues = [("Intro", 4_000), ("Last Drop", 200_000), ("Drop", 64_000), ("Outro", 280_000)]
        self.assertEqual(preview_points(cues, length_s=320), PreviewPoints(64_000, 4_000, 280_000))

    def test_start_cue_counts_as_mix_in(self):
        self.assertEqual(preview_points([("Start", 1_500)], length_s=300).mix_in_ms, 1_500)

    def test_last_drop_is_used_without_drop(self):
        self.assertEqual(preview_points([("Last Drop", 150_000)], length_s=300).preview_ms, 150_000)

    def test_unnamed_cue_after_the_intro_is_used(self):
        # A liegt ganz am Anfang (zählt nicht), B ist der erste Cue im Song
        self.assertEqual(preview_points([("", 0), ("", 90_000), ("", 45_000)], length_s=300).preview_ms, 45_000)

    def test_without_cues_uses_a_third_the_start_and_thirty_seconds_before_the_end(self):
        self.assertEqual(preview_points([], length_s=300), PreviewPoints(100_000, 0, 270_000))

    def test_cues_outside_the_song_are_ignored(self):
        self.assertEqual(preview_points([("Drop", 900_000)], length_s=300).preview_ms, 100_000)

    def test_short_or_unknown_length_never_goes_negative(self):
        self.assertEqual(preview_points([], length_s=20), PreviewPoints(6_666, 0, 0))
        self.assertEqual(preview_points([("Drop", 30_000)], length_s=0), PreviewPoints(30_000, 0, 0))


class DropPointsTests(unittest.TestCase):
    def test_drop_and_last_drop_fall_back_to_each_other(self):
        self.assertEqual(drop_points([("Drop", 30_000), ("Last Drop", 200_000)]), (30_000, 200_000))
        self.assertEqual(drop_points([("Drop", 30_000)]), (30_000, 30_000))
        self.assertEqual(drop_points([("Last Drop", 200_000)]), (200_000, 200_000))
        self.assertEqual(drop_points([("Intro", 0)]), (None, None))

    def test_break_cue_is_read_and_moves_onto_the_grid(self):
        self.assertEqual(break_point([("Drop", 30_000), ("Break", 90_000)]), 90_000)
        self.assertIsNone(break_point([("Drop", 30_000)]))
        song = Candidate(id="1", energy=5, break_ms=3_700)
        self.assertEqual(on_beat_grid(song, BeatGridTests.GRID).break_ms, 3_779)
        self.assertEqual(song_json(song)["break_ms"], 3_700)


class BeatGridTests(unittest.TestCase):
    GRID = BeatGrid(downbeats_ms=(1_889, 3_779, 5_669, 7_559), bpm=127.0)

    def test_snaps_to_the_nearest_bar_start(self):
        self.assertEqual(snap_to_downbeat(472, self.GRID), 1_889)     # Intro auf Schlag 2 -> nächster Takt
        self.assertEqual(snap_to_downbeat(3_700, self.GRID), 3_779)
        self.assertEqual(snap_to_downbeat(99_000, self.GRID), 7_559)

    def test_song_points_move_onto_the_grid_and_get_the_exact_tempo(self):
        song = Candidate(id="1", energy=5, bpm=127, preview_ms=3_700, mix_in_ms=472, mix_out_ms=7_500,
                         drop_ms=3_779, last_drop_ms=5_600)

        aligned = on_beat_grid(song, self.GRID)

        self.assertEqual((aligned.preview_ms, aligned.mix_in_ms, aligned.mix_out_ms), (3_779, 1_889, 7_559))
        self.assertEqual((aligned.drop_ms, aligned.last_drop_ms), (3_779, 5_669))
        self.assertEqual(aligned.bpm_exact, 127.0)
        self.assertTrue(aligned.on_grid)

    def test_cues_far_from_any_downbeat_stay_and_mark_the_song_off_grid(self):
        # Beatgrid deckt nur den Anfang ab: Drop bei 3:00 darf nicht auf 0:07 springen
        song = Candidate(id="1", energy=5, preview_ms=180_000, mix_in_ms=1_900, drop_ms=180_000)

        aligned = on_beat_grid(song, self.GRID)

        self.assertEqual(aligned.drop_ms, 180_000)
        self.assertEqual(aligned.mix_in_ms, 1_889)
        self.assertFalse(aligned.on_grid)

    def test_without_grid_nothing_changes(self):
        song = Candidate(id="1", energy=5, preview_ms=3_700)
        self.assertEqual(on_beat_grid(song, None), song)


class PlanJsonTests(unittest.TestCase):
    def test_songs_carry_file_and_preview_points(self):
        song = Candidate(id="1", energy=5, path="/Music/a.aiff", preview_ms=64_000, mix_in_ms=4_000, mix_out_ms=280_000,
                         bpm_exact=126.5, drop_ms=64_000, last_drop_ms=200_000, on_grid=True)
        slot = plan_set([song, cand("2", 5)], PlanRequest(curve="flat", slots=1, locked={0: "1"}))
        data = plan_json(slot, pool_size=2)["slots"][0]["song"]
        self.assertEqual((data["path"], data["preview_ms"], data["mix_in_ms"], data["mix_out_ms"]),
                         ("/Music/a.aiff", 64_000, 4_000, 280_000))
        self.assertEqual((data["bpm_exact"], data["drop_ms"], data["last_drop_ms"], data["on_grid"]),
                         (126.5, 64_000, 200_000, True))


if __name__ == "__main__":
    unittest.main()
