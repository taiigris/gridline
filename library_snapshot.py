"""Gibt der App alles, was der Profil-Editor braucht, als eine JSON-Zeile aus (liest nur).

- songs: Regel-Daten aller Songs in "Tracks/All" (für die Live-Zählung im Regel-Editor)
- my_tags: alle MyTags aus Rekordbox
- gridline: das eingebaute Gridline-Profil (Genre-Gruppen und BPM-Bereiche aus genre_config.py)

Geht auch, während Rekordbox läuft.
"""
import json
import sys

from pyrekordbox import MasterDatabase

from genre_config import (
    ALL_IN_GENRE_NAME,
    BPM_RANGES,
    FOLDER_NAME,
    GENRE_GROUPS,
    MIN_SONGS_FOR_BPM_SPLIT,
    MIN_SONGS_PER_BPM_PLAYLIST,
    PLAYLIST_NAME,
    UNKNOWN_GENRE,
)
from profiles import RESERVED_PROFILE_NAMES, UNMATCHED_PLAYLIST_NAME
from sort_by_profile import song_facts
from sort_rekordbox_playlist import find_folder, load_songs


def gridline_profile() -> dict:
    return {
        "folder_name": FOLDER_NAME,
        "genre_groups": [{"name": name, "genres": genres} for name, genres in GENRE_GROUPS.items()],
        "bpm_ranges": [{"name": name, "min": low, "max": high} for name, low, high in BPM_RANGES],
        "min_songs_for_bpm_split": MIN_SONGS_FOR_BPM_SPLIT,
        "min_songs_per_bpm_playlist": MIN_SONGS_PER_BPM_PLAYLIST,
        "all_in_genre_name": ALL_IN_GENRE_NAME,
        "unknown_genre": UNKNOWN_GENRE,
    }


def main() -> None:
    db = MasterDatabase()
    try:
        songs = load_songs(db, find_folder(db, FOLDER_NAME), PLAYLIST_NAME)
        snapshot = {
            "songs": [song_facts(c).to_dict() for c in songs],
            "my_tags": sorted({t.Name for t in db.get_my_tag().all() if t.Name}, key=str.casefold),
            "gridline": gridline_profile(),
            # Für die Prüfung in der App – dieselben Namen wie profiles.parse_store
            "reserved_profile_names": sorted(RESERVED_PROFILE_NAMES),
            "unmatched_playlist_name": UNMATCHED_PLAYLIST_NAME,
        }
    finally:
        db.close()
    sys.stdout.write(json.dumps(snapshot, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
