import unittest
from types import SimpleNamespace

from genre_config import NEW_PLAYLIST_NAME, PLAYLIST_NAME, UNKNOWN_GENRE
from sort_rekordbox_playlist import find_new_songs, genres_to_sync


def song(song_id: str) -> SimpleNamespace:
    return SimpleNamespace(ID=song_id)


class GenresToSyncTests(unittest.TestCase):
    def test_unknown_genre_is_synced_even_when_no_song_is_left_without_genre(self):
        # Arrange: alle früher unbekannten Songs haben inzwischen ein Genre
        groups = {"Tech House": [song("1")]}

        # Act
        genres = genres_to_sync(groups)

        # Assert: 'Unbekanntes Genre' wird trotzdem abgeglichen (und dadurch geleert)
        self.assertIn(UNKNOWN_GENRE, genres)

    def test_unknown_genre_is_listed_only_once(self):
        groups = {UNKNOWN_GENRE: [song("1")], "House": [song("2")]}
        self.assertEqual(genres_to_sync(groups).count(UNKNOWN_GENRE), 1)

    def test_reserved_playlist_names_are_never_genres(self):
        groups = {PLAYLIST_NAME: [song("1")], NEW_PLAYLIST_NAME: [song("2")], "House": [song("3")]}
        genres = genres_to_sync(groups)
        self.assertNotIn(PLAYLIST_NAME, genres)
        self.assertNotIn(NEW_PLAYLIST_NAME, genres)

    def test_genres_are_sorted_case_insensitive(self):
        groups = {"techno": [song("1")], "Afro House": [song("2")]}
        genres = genres_to_sync(groups)
        self.assertLess(genres.index("Afro House"), genres.index("techno"))


class FindNewSongsTests(unittest.TestCase):
    def test_song_that_got_a_genre_counts_as_new(self):
        # Arrange: Song stand in 'Unbekanntes Genre', hat jetzt 'Tech House'
        moved = song("1")
        groups = {"Tech House": [moved]}

        # Act
        new_songs = find_new_songs(groups, known_ids=set(), unknown_ids={"1"})

        # Assert
        self.assertEqual(new_songs, [moved])

    def test_song_still_without_genre_is_not_new_again(self):
        groups = {UNKNOWN_GENRE: [song("1")]}
        self.assertEqual(find_new_songs(groups, known_ids=set(), unknown_ids={"1"}), [])

    def test_song_already_in_genre_list_is_not_new(self):
        groups = {"House": [song("1")]}
        self.assertEqual(find_new_songs(groups, known_ids={"1"}, unknown_ids=set()), [])

    def test_never_sorted_song_is_new(self):
        fresh = song("1")
        groups = {UNKNOWN_GENRE: [fresh]}
        self.assertEqual(find_new_songs(groups, known_ids=set(), unknown_ids=set()), [fresh])


if __name__ == "__main__":
    unittest.main()
