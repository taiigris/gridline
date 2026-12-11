import json
import tempfile
import unittest
from pathlib import Path

from profiles import (
    GRIDLINE_PROFILE_ID,
    ProfileError,
    Rules,
    SongFacts,
    load_store,
    owned_profile_folder_names,
    save_state,
    parse_store,
    profile_folder_names,
    rules_match,
)

FIXTURES = Path(__file__).parent / "fixtures"


def facts(**values) -> SongFacts:
    defaults = {"id": "1", "genre": "House", "main_genre": "House", "bpm": 124}
    return SongFacts(**{**defaults, **values})


def store_json(profiles: list, default: str = GRIDLINE_PROFILE_ID) -> dict:
    return {"version": 1, "default_profile": default, "profiles": profiles}


def profile(name: str = "Club", folders: list | None = None, profile_id: str = "p1") -> dict:
    return {"id": profile_id, "name": name, "folders": folders or []}


class SharedRuleCasesTests(unittest.TestCase):
    """Dieselben Fälle prüft auch die Swift-App – beide Seiten müssen gleich entscheiden."""

    def test_all_shared_cases(self):
        cases = json.loads((FIXTURES / "rule_cases.json").read_text(encoding="utf-8"))["cases"]
        for case in cases:
            with self.subTest(case["name"]):
                song = SongFacts.from_dict({"id": "x", **case["song"]})
                self.assertEqual(rules_match(Rules.from_dict(case["rules"]), song), case["matches"])


class RulesTests(unittest.TestCase):
    def test_rules_are_combined(self):
        # Arrange
        outer = Rules(genres=("House",))
        inner = Rules(bpm_min=120, bpm_max=123)

        # Act
        combined = outer.combined(inner)

        # Assert
        self.assertTrue(rules_match(combined, facts(bpm=122)))
        self.assertFalse(rules_match(combined, facts(bpm=125)))
        self.assertFalse(rules_match(combined, facts(genre="Techno", main_genre="Techno", bpm=122)))

    def test_combined_rules_take_the_narrower_bpm_range(self):
        combined = Rules(bpm_min=120, bpm_max=130).combined(Rules(bpm_min=124, bpm_max=135))
        self.assertEqual((combined.bpm_min, combined.bpm_max), (124, 130))

    def test_unknown_rule_key_is_rejected(self):
        with self.assertRaises(ProfileError):
            Rules.from_dict({"genre": ["House"]})

    def test_min_above_max_is_rejected(self):
        with self.assertRaises(ProfileError):
            Rules.from_dict({"bpm_min": 130, "bpm_max": 120})


class ParseStoreTests(unittest.TestCase):
    def test_missing_file_means_gridline_default_without_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = load_store(Path(tmp) / "profiles.json")
        self.assertEqual(store.default_profile, GRIDLINE_PROFILE_ID)
        self.assertEqual(store.profiles, ())

    def test_folder_without_playlists_becomes_single_playlist(self):
        data = store_json([profile(folders=[{"id": "f1", "name": "Warm-up", "rules": {"bpm_max": 122}}])])
        folder = parse_store(data).profiles[0].folders[0]
        self.assertEqual(folder.playlists, ())

    def test_default_must_exist(self):
        with self.assertRaises(ProfileError):
            parse_store(store_json([profile()], default="gibt-es-nicht"))

    def test_profile_name_must_not_be_a_reserved_list(self):
        for name in ("All", "neu", "Sets", "Nicht analysiert", "Unbekanntes Genre"):
            with self.subTest(name), self.assertRaises(ProfileError):
                parse_store(store_json([profile(name=name)]))

    def test_profile_name_must_not_be_a_main_genre(self):
        # Sonst würde die Genre-Sortierung den Profil-Ordner als Genre-Ordner behandeln
        with self.assertRaises(ProfileError):
            parse_store(store_json([profile(name="tech house")]))

    def test_duplicate_profile_names_are_rejected(self):
        with self.assertRaises(ProfileError):
            parse_store(store_json([profile("Club", profile_id="a"), profile("club", profile_id="b")]))

    def test_duplicate_folder_names_are_rejected(self):
        folders = [{"id": "a", "name": "Peak"}, {"id": "b", "name": "PEAK"}]
        with self.assertRaises(ProfileError):
            parse_store(store_json([profile(folders=folders)]))

    def test_unmatched_list_name_is_reserved_inside_a_profile(self):
        with self.assertRaises(ProfileError):
            parse_store(store_json([profile(folders=[{"id": "a", "name": "Nicht zugeordnet"}])]))

    def test_empty_names_are_rejected(self):
        with self.assertRaises(ProfileError):
            parse_store(store_json([profile(folders=[{"id": "a", "name": "  "}])]))

    def test_broken_json_gives_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profiles.json"
            path.write_text("{kaputt", encoding="utf-8")
            with self.assertRaises(ProfileError):
                load_store(path)

    def test_profile_folder_names_lists_all_custom_profiles(self):
        store = parse_store(store_json([profile("Club", profile_id="a"), profile("Bar", profile_id="b")]))
        self.assertEqual(profile_folder_names(store), {"club", "bar"})


class OwnedProfileFolderNamesTests(unittest.TestCase):
    def test_only_folders_gridline_has_synced_are_owned(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            save_state({"a": {"name": "Club ", "entries": {}}, "b": {"entries": {}}}, path)
            self.assertEqual(owned_profile_folder_names(path), {"club"})

    def test_broken_state_owns_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text("kaputt", encoding="utf-8")
            self.assertEqual(owned_profile_folder_names(path), set())


if __name__ == "__main__":
    unittest.main()
