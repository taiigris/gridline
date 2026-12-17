import unittest

from song_style import is_edit


class IsEditTests(unittest.TestCase):
    def test_official_club_releases_are_not_edits(self):
        for artist, title, label in (
            ("James Hurr", "Til We Break It Down (Extended Mix)", "Toolroom"),
            ("Cajmere, Dajae", "Brighter Days (Marco Lys Remix)", "Cajual"),
            ("Philemon", "Darling (Original Mix)", "Four Music"),
            ("Mau P", "TESLA (Extended Mix)", "Insomniac"),
        ):
            with self.subTest(title):
                self.assertFalse(is_edit(artist, title, label))

    def test_mashups_bootlegs_and_edit_packs_are_edits(self):
        for artist, title, label in (
            ("ANIKET X DEMON", "027 - HIPS DONT LIE X BANANZA - AFRO", ""),
            ("ANIKET X DEMON", "CLARITY - AFRO", ""),
            ("Don Dolla x Armand Van Helden", "Miracle Maker x I Want Your Soul (Dukey Mashup)", ""),
            ("Eliminate", "Morepwr (Ceadie Bootleg)", ""),
            ("", "Sweat_Snoop_Dogg_vs_David_Guetta_vs_MORTEN_Future_Rave", ""),
            ("Deville", "Bon Jovi - Livin' On A Prayer (Deville Edit)", "DJ Edits"),
        ):
            with self.subTest(title):
                self.assertTrue(is_edit(artist, title, label))

    def test_unreleased_remix_of_a_pop_song_is_an_edit(self):
        self.assertTrue(is_edit("", "Coldplay - A Sky Full Of Stars (SPIRITO Remix)", ""))

    def test_plain_track_without_label_is_not_an_edit(self):
        self.assertFalse(is_edit("Bun Xapa", "PREMIERE INA MAGNIFIK", ""))


if __name__ == "__main__":
    unittest.main()
