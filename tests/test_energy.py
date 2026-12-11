import unittest

import numpy as np

from energy import (
    SOURCE_AUTO,
    SOURCE_MANUAL,
    SOURCE_MIK,
    EnergyInput,
    Features,
    parse_mik_energy,
    resolve_energies,
    waveform_features,
)


def item(song_id: str, bpm: int = 124, loudness: float = 50, drive: float = 0.5, mood: int = 2,
         comment: str = "") -> EnergyInput:
    return EnergyInput(id=song_id, comment=comment, features=Features(bpm, loudness, drive, mood))


class ParseMikEnergyTests(unittest.TestCase):
    def test_reads_common_mixed_in_key_formats(self):
        for comment, expected in (("11A - Energy 7", 7), ("Energy 10", 10), ("Cm - energy 4", 4), ("8A-Energy3", 3)):
            with self.subTest(comment):
                self.assertEqual(parse_mik_energy(comment), expected)

    def test_ignores_comments_without_valid_energy(self):
        for comment in ("", None, "Energy drink remix", "Energy 0", "Energy 11", "Synergy 5"):
            with self.subTest(comment):
                self.assertIsNone(parse_mik_energy(comment))


class WaveformFeaturesTests(unittest.TestCase):
    def test_louder_and_fuller_track_scores_higher(self):
        # Arrange: ruhiger Song vs. Song, der fast durchgehend voll aufdreht
        calm = np.tile(np.array([[20, 15, 5]], dtype=np.uint8), (1000, 1))
        calm[400:500] = [60, 40, 20]
        driving = np.tile(np.array([[60, 45, 30]], dtype=np.uint8), (1000, 1))

        # Act
        calm_features = waveform_features(calm)
        driving_features = waveform_features(driving)

        # Assert
        self.assertGreater(driving_features[0], calm_features[0])   # Lautheit
        self.assertGreater(driving_features[1], calm_features[1])   # Drive

    def test_empty_waveform_has_no_features(self):
        self.assertIsNone(waveform_features(np.zeros((0, 3), dtype=np.uint8)))


class ResolveEnergiesTests(unittest.TestCase):
    def test_manual_beats_mik_beats_auto(self):
        # Arrange
        items = [item("1", comment="Energy 9"), item("2", comment="Energy 9"), item("3")]

        # Act
        result = resolve_energies(items, overrides={"1": 2})

        # Assert
        self.assertEqual(result["1"][:2], (2, SOURCE_MANUAL))
        self.assertEqual(result["2"][:2], (9, SOURCE_MIK))
        self.assertEqual(result["3"][1], SOURCE_AUTO)

    def test_auto_energy_follows_bpm_loudness_drive_and_mood(self):
        items = [item("low", bpm=118, loudness=30, drive=0.1, mood=3),
                 item("mid", bpm=125, loudness=50, drive=0.4, mood=2),
                 item("high", bpm=140, loudness=80, drive=0.9, mood=1)]
        result = resolve_energies(items, overrides={})
        self.assertLess(result["low"][0], result["mid"][0])
        self.assertLess(result["mid"][0], result["high"][0])

    def test_auto_energy_spans_one_to_ten(self):
        items = [item(str(i), bpm=110 + i, loudness=i, drive=i / 100, mood=2) for i in range(100)]
        energies = [value.energy for value in resolve_energies(items, overrides={}).values()]
        self.assertEqual((min(energies), max(energies)), (1, 10))

    def test_song_without_analysis_and_without_tag_has_no_energy(self):
        result = resolve_energies([EnergyInput(id="1", comment="", features=None)], overrides={})
        self.assertNotIn("1", result)

    def test_result_is_deterministic(self):
        items = [item(str(i), loudness=50, drive=0.5) for i in range(20)]
        self.assertEqual(resolve_energies(items, {}), resolve_energies(list(reversed(items)), {}))


if __name__ == "__main__":
    unittest.main()
