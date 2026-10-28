"""Verschiebt deine Set-Wiedergabelisten in den Rekordbox-Ordner "Tracks/Sets".

Legt "Sets" in "Tracks" an (falls nötig) und verschiebt jede Wiedergabeliste aus
SET_PLAYLISTS (genre_config.py) dorthin – in der dort angegebenen Reihenfolge.
Inhalt, Cues und Song-Reihenfolge der Sets bleiben unverändert.
Sets, die schon in "Tracks/Sets" liegen, werden übersprungen.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python move_sets_to_tracks.py --dry-run
    python move_sets_to_tracks.py
"""
import argparse
import sys

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from genre_config import FOLDER_NAME, SET_PLAYLISTS, SETS_FOLDER_NAME
from sort_rekordbox_playlist import backup_database, ensure_folder, find_child, find_folder


def find_set(db: MasterDatabase, name: str):
    """Sucht genau eine normale Wiedergabeliste mit diesem Namen (egal wo)."""
    playlists = [p for p in db.get_playlist(Name=name).all() if not p.is_folder]
    if len(playlists) != 1:
        print(f"[!] '{name}': {len(playlists)} Wiedergabelisten gefunden, erwartet 1 – übersprungen.")
        return None
    return playlists[0]


def move_sets(db: MasterDatabase, tracks, dry_run: bool) -> int:
    """Verschiebt alle Sets nach Tracks/Sets. Gibt die Anzahl verschobener Sets zurück."""
    sets_folder = ensure_folder(db, tracks, SETS_FOLDER_NAME, dry_run)
    if sets_folder is None:
        print(f"[~] Ordner '{FOLDER_NAME}/{SETS_FOLDER_NAME}' wird angelegt")

    moved = 0
    for name in SET_PLAYLISTS:
        playlist = find_set(db, name)
        if playlist is None:
            continue
        if sets_folder is not None and playlist.ParentID == sets_folder.ID:
            print(f"[=] {name}: liegt schon in '{SETS_FOLDER_NAME}'")
            continue
        print(f"[{'~' if dry_run else '✓'}] {name} ({len(playlist.Songs)} Songs) ➔ {FOLDER_NAME}/{SETS_FOLDER_NAME}")
        if not dry_run:
            db.move_playlist(playlist, sets_folder)
        moved += 1
    return moved


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Set-Wiedergabelisten nach Tracks/Sets verschieben.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        tracks = find_folder(db, FOLDER_NAME)
        if find_child(db, tracks, SETS_FOLDER_NAME, is_folder=False) is not None:
            sys.exit(f"Fehler: In '{FOLDER_NAME}' gibt es eine Wiedergabeliste '{SETS_FOLDER_NAME}'. Bitte umbenennen.")

        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")
        moved = move_sets(db, tracks, args.dry_run)

        if args.dry_run:
            print(f"\nProbelauf – würde {moved} Sets verschieben. Nichts wurde geändert.")
            return
        db.commit()
        print(f"\nFertig! {moved} Sets nach '{FOLDER_NAME}/{SETS_FOLDER_NAME}' verschoben.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
