import unittest

from profiles import UNMATCHED_PLAYLIST_NAME, FolderSpec, PlaylistSpec, Profile, Rules, SongFacts
from sort_by_profile import UNMATCHED_ID, assign_songs, entry_renames, name_conflict, state_after


def song(song_id: str, genre: str = "House", bpm: int = 124) -> SongFacts:
    return SongFacts(id=song_id, genre=genre, main_genre=genre, bpm=bpm)


def lists_by_name(planned) -> dict[str, list[str]]:
    return {p.name: p.song_ids for p in planned}


class AssignSongsTests(unittest.TestCase):
    def test_folder_without_playlists_is_one_list(self):
        # Arrange
        profile = Profile("p", "Club", (FolderSpec("f", "Warm-up", Rules(bpm_max=122)),))
        songs = [song("1", bpm=120), song("2", bpm=128)]

        # Act
        planned = assign_songs(profile, songs)

        # Assert
        warm_up = next(p for p in planned if p.name == "Warm-up")
        self.assertIsNone(warm_up.folder)
        self.assertEqual(warm_up.song_ids, ["1"])

    def test_playlists_inherit_the_folder_rules(self):
        playlists = (PlaylistSpec("a", "Langsam", Rules(bpm_max=124)), PlaylistSpec("b", "Schnell", Rules(bpm_min=125)))
        profile = Profile("p", "Club", (FolderSpec("f", "House", Rules(genres=("House",)), playlists),))
        songs = [song("1", bpm=122), song("2", bpm=128), song("3", genre="Techno", bpm=122)]

        planned = assign_songs(profile, songs)

        self.assertEqual(lists_by_name(planned)["Langsam"], ["1"])
        self.assertEqual(lists_by_name(planned)["Schnell"], ["2"])
        self.assertTrue(all(p.folder == "House" for p in planned if p.name in ("Langsam", "Schnell")))

    def test_song_can_be_in_several_lists(self):
        folders = (FolderSpec("a", "Alle House", Rules(genres=("House",))), FolderSpec("b", "Bis 124", Rules(bpm_max=124)))
        planned = assign_songs(Profile("p", "Club", folders), [song("1", bpm=124)])
        self.assertEqual(lists_by_name(planned)["Alle House"], ["1"])
        self.assertEqual(lists_by_name(planned)["Bis 124"], ["1"])

    def test_songs_matching_nothing_go_to_unmatched(self):
        profile = Profile("p", "Club", (FolderSpec("f", "Techno", Rules(genres=("Techno",))),))
        planned = assign_songs(profile, [song("1", genre="Trance")])
        unmatched = next(p for p in planned if p.entry_id == UNMATCHED_ID)
        self.assertEqual(unmatched.name, UNMATCHED_PLAYLIST_NAME)
        self.assertEqual(unmatched.song_ids, ["1"])

    def test_song_order_follows_all(self):
        profile = Profile("p", "Club", (FolderSpec("f", "Alles"),))
        planned = assign_songs(profile, [song("3"), song("1"), song("2")])
        self.assertEqual(lists_by_name(planned)["Alles"], ["3", "1", "2"])


class EntryRenamesTests(unittest.TestCase):
    def test_renamed_folder_is_detected(self):
        profile = Profile("p", "Club", (FolderSpec("f", "Opening"),))
        renames = entry_renames({"name": "Club", "entries": {"f": "Warm-up"}}, profile)
        self.assertEqual(renames, {"f": "Warm-up"})

    def test_unchanged_and_new_entries_are_not_renames(self):
        profile = Profile("p", "Club", (FolderSpec("f", "Opening"), FolderSpec("g", "Neu dazu")))
        self.assertEqual(entry_renames({"name": "Club", "entries": {"f": "Opening"}}, profile), {})

    def test_renamed_playlist_inside_folder_is_detected(self):
        folder = FolderSpec("f", "Peak", playlists=(PlaylistSpec("x", "130+"),))
        renames = entry_renames({"entries": {"f": "Peak", "x": "Schnell"}}, Profile("p", "Club", (folder,)))
        self.assertEqual(renames, {"x": "Schnell"})

    def test_missing_state_means_no_renames(self):
        self.assertEqual(entry_renames({}, Profile("p", "Club", (FolderSpec("f", "A"),))), {})


class StateAfterTests(unittest.TestCase):
    def test_failed_renames_keep_the_old_name_so_they_are_retried(self):
        # Arrange
        profile = Profile("p", "Club", (FolderSpec("f", "Opening"), FolderSpec("g", "Peak")))

        # Act
        state = state_after(profile, failed={"f": "Warm-up"}, old_profile_name=None)

        # Assert
        self.assertEqual(state, {"name": "Club", "entries": {"f": "Warm-up", "g": "Peak"}})

    def test_failed_profile_rename_keeps_old_profile_name(self):
        state = state_after(Profile("p", "Club"), failed={}, old_profile_name="Bar")
        self.assertEqual(state["name"], "Bar")


class NameConflictTests(unittest.TestCase):
    def test_profile_named_like_a_library_genre_is_refused(self):
        songs = [SongFacts(id="1", genre="Reggae", main_genre="Reggae")]
        self.assertIsNotNone(name_conflict("reggae", songs, existing=None, is_owned=False))

    def test_existing_folder_not_created_by_gridline_is_refused(self):
        self.assertIsNotNone(name_conflict("Club", [], existing="folder", is_owned=False))

    def test_existing_playlist_with_same_name_is_refused(self):
        self.assertIsNotNone(name_conflict("Club", [], existing="playlist", is_owned=True))

    def test_own_folder_is_fine(self):
        self.assertIsNone(name_conflict("Club", [], existing="folder", is_owned=True))

    def test_new_name_is_fine(self):
        self.assertIsNone(name_conflict("Club", [song("1")], existing=None, is_owned=False))


if __name__ == "__main__":
    unittest.main()
