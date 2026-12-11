"""Gibt der App alles, was der Profil-Editor braucht, als eine JSON-Zeile aus (liest nur).

- songs: Regel-Daten aller Songs in "Tracks/All" inkl. Energie, Titel und Künstler
  (für die Live-Zählung im Regel-Editor und den Set-Builder)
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
from energy import load_energies
from set_builder import CURVES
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


def song_snapshot(content, energy) -> dict:
    """Regel-Daten plus Anzeige-Infos (Titel, Künstler, Länge, Energie-Quelle) eines Songs."""
    facts = song_facts(content, energy.energy if energy else 0).to_dict()
    return {**facts,
            "title": content.Title or content.FileNameL or "",
            "artist": content.Artist.Name if content.Artist else "",
            "length": int(content.Length or 0),
            "energy_source": energy.source if energy else ""}


def main() -> None:
    db = MasterDatabase()
    try:
        songs = load_songs(db, find_folder(db, FOLDER_NAME), PLAYLIST_NAME)
        energies = load_energies(db, songs)
        snapshot = {
            "songs": [song_snapshot(c, energies.get(str(c.ID))) for c in songs],
            "my_tags": sorted({t.Name for t in db.get_my_tag().all() if t.Name}, key=str.casefold),
            "gridline": gridline_profile(),
            # Für die Prüfung in der App – dieselben Namen wie profiles.parse_store
            "reserved_profile_names": sorted(RESERVED_PROFILE_NAMES),
            "unmatched_playlist_name": UNMATCHED_PLAYLIST_NAME,
            # Kurven des Set-Builders (Position 0–1, Energie 1–10) für die Vorschau
            "curves": {name: [list(point) for point in points] for name, points in CURVES.items()},
        }
    finally:
        db.close()
    sys.stdout.write(json.dumps(snapshot, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
