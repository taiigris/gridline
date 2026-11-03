"""Prüft, ob alle Songs in "Tracks" von Rekordbox analysiert sind (Beatgrid, Wellenform, Tonart).

Songs, die CratePrep importiert, stehen nur in der Datenbank – analysieren kann sie nur Rekordbox selbst.
Dieses Skript findet alle nicht analysierten Songs im Ordner "Tracks":
    - neue Songs (noch in keiner Genre-Liste) und
    - schon einsortierte Songs (in Genre-/BPM-Listen oder Sets).
Sie landen in der Wiedergabeliste "Tracks/Nicht analysiert". Songs, die inzwischen analysiert sind,
werden dort bei jedem Lauf wieder entfernt; ist nichts mehr offen, bleibt die Liste leer.
Streams (Beatport, Spotify …) werden übersprungen – die analysiert Rekordbox beim Abspielen.

Danach in Rekordbox: "Tracks/Nicht analysiert" öffnen, alle Songs markieren (Cmd+A),
Rechtsklick ➔ "Titel analysieren". Anschließend "Nach Genre & BPM sortieren" erneut ausführen,
damit Songs mit korrigierten BPM in die richtigen BPM-Listen wandern.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python check_analysis.py --dry-run
    python check_analysis.py
"""
import argparse
import sys

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from genre_config import FOLDER_NAME, NEW_PLAYLIST_NAME, PLAYLIST_NAME
# UNANALYSED_PLAYLIST_NAME steht bewusst nicht in genre_config.py: ältere Einstellungsdateien kennen ihn nicht.
from sort_rekordbox_playlist import (
    UNANALYSED_PLAYLIST_NAME,
    backup_database,
    find_child,
    find_folder,
    playlist_song_ids,
    sync_playlist,
)
MAX_LISTED_SONGS = 50


# ==========================================
# PRÜFUNG
# ==========================================
def is_local_file(content) -> bool:
    """Echte Datei auf der Platte (keine Beatport-/Spotify-Streams)."""
    path = content.FolderPath or ""
    return path.startswith("/") and not path.startswith("/v4/catalog/")


def is_analysed(content) -> bool:
    """Rekordbox hat den Song analysiert: Analyse-Flag gesetzt und Analysedatei (ANLZ) vorhanden."""
    return bool(content.Analysed) and bool(content.AnalysisDataPath)


def find_unanalysed(songs: list, sorted_ids: set[str]) -> tuple[list, list]:
    """Teilt nicht analysierte lokale Songs in (neu, schon einsortiert). Reihenfolge bleibt, ohne Duplikate."""
    unique = list({c.ID: c for c in songs}.values())
    missing = [c for c in unique if is_local_file(c) and not is_analysed(c)]
    new = [c for c in missing if c.ID not in sorted_ids]
    already_sorted = [c for c in missing if c.ID in sorted_ids]
    return new, already_sorted


# ==========================================
# REKORDBOX
# ==========================================
def collect_songs(db: MasterDatabase, playlist) -> list:
    """Alle Songs einer Wiedergabeliste bzw. eines Ordners (rekursiv), in Listen-Reihenfolge."""
    if not playlist.is_folder:
        entries = sorted(playlist.Songs, key=lambda e: e.TrackNo or 0)
        return [e.Content for e in entries if e.Content is not None]
    songs: list = []
    for child in sorted(db.get_playlist(ParentID=playlist.ID).all(), key=lambda p: p.Seq or 0):
        songs += collect_songs(db, child)
    return songs


def load_tracks(db: MasterDatabase, tracks) -> tuple[list, set[str]]:
    """(alle Songs in 'Tracks', IDs der schon einsortierten Songs).

    Einsortiert = steht in einer Liste außer 'All', 'Neu' und 'Nicht analysiert'.
    """
    unsorted_lists = {name.casefold() for name in (PLAYLIST_NAME, NEW_PLAYLIST_NAME, UNANALYSED_PLAYLIST_NAME)}
    songs: list = []
    sorted_ids: set[str] = set()
    for child in sorted(db.get_playlist(ParentID=tracks.ID).all(), key=lambda p: p.Seq or 0):
        if child.Name.casefold() == UNANALYSED_PLAYLIST_NAME.casefold():
            continue
        songs += collect_songs(db, child)
        if child.Name.casefold() not in unsorted_lists:
            sorted_ids |= playlist_song_ids(db, child)
    return songs, sorted_ids


def sync_unanalysed(db: MasterDatabase, tracks, songs: list, dry_run: bool) -> None:
    """Gleicht 'Tracks/Nicht analysiert' ab: offene Songs rein, inzwischen analysierte raus."""
    playlist = find_child(db, tracks, UNANALYSED_PLAYLIST_NAME, is_folder=False)
    managed_ids = {c.ID for c in songs} | (playlist_song_ids(db, playlist) if playlist else set())
    sync_playlist(db, tracks, UNANALYSED_PLAYLIST_NAME, songs, managed_ids, dry_run,
                  label=f"{FOLDER_NAME}/{UNANALYSED_PLAYLIST_NAME}", playlist=playlist)


def song_label(content) -> str:
    artist = content.Artist.Name if content.Artist else "?"
    return f"{artist} – {content.Title or content.FileNameL or content.ID}"


def print_report(new: list, already_sorted: list) -> None:
    for title, songs in (("Neue Songs", new), ("Schon einsortierte Songs", already_sorted)):
        print(f"{title} ohne Analyse: {len(songs)}")
        for content in songs[:MAX_LISTED_SONGS]:
            print(f"    - {song_label(content)}")
        if len(songs) > MAX_LISTED_SONGS:
            print(f"    … und {len(songs) - MAX_LISTED_SONGS} weitere")
    print()


def print_next_steps(missing: int, dry_run: bool) -> None:
    if missing == 0:
        print("Fertig! Alle Songs in 'Tracks' sind analysiert.")
        return
    if dry_run:
        print(f"Probelauf – {missing} Songs würden in '{FOLDER_NAME}/{UNANALYSED_PLAYLIST_NAME}' stehen. "
              "Nichts wurde geändert.")
        return
    print(f"[!] {missing} Songs sind nicht analysiert. So geht's weiter:\n"
          f"    1. Rekordbox öffnen ➔ '{FOLDER_NAME}/{UNANALYSED_PLAYLIST_NAME}'\n"
          "    2. Alle Songs markieren (Cmd+A) ➔ Rechtsklick ➔ 'Titel analysieren'\n"
          "    3. Rekordbox schließen und 'Nach Genre & BPM sortieren' erneut ausführen")


# ==========================================
# START
# ==========================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rekordbox: nicht analysierte Songs in 'Tracks' finden.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        tracks = find_folder(db, FOLDER_NAME)
        songs, sorted_ids = load_tracks(db, tracks)
        new, already_sorted = find_unanalysed(songs, sorted_ids)
        print(f"'{FOLDER_NAME}': {len({c.ID for c in songs})} Songs geprüft\n")
        print_report(new, already_sorted)

        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")
        sync_unanalysed(db, tracks, new + already_sorted, args.dry_run)
        if not args.dry_run:
            db.commit()
        print_next_steps(len(new) + len(already_sorted), args.dry_run)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
