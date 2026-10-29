"""Korrigiert falsche Rekordbox-Genres anhand einer Liste (Standard: genre_fixes.tsv).

Die Liste ist eine Tabelle mit Tabulatoren und Kopfzeile:
    ContentID   Genre   Song (nur zur Info)   Altes Genre
Nur ContentID und Genre werden benutzt, der Rest dient dir zum Nachlesen.
Ein Genre, das es in Rekordbox noch nicht gibt, wird angelegt.

Danach neu einsortieren mit sort_rekordbox_playlist.py – die Songs wandern dann
aus den alten Genre-Listen in die neuen.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python fix_genres.py --dry-run
    python fix_genres.py
    python fix_genres.py --liste meine_fixes.tsv
"""
import argparse
import csv
import sys
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from import_tracks import get_or_add
from sort_rekordbox_playlist import backup_database, clean_genre

DEFAULT_FIXES = Path(__file__).resolve().parent / "genre_fixes.tsv"


def read_fixes(path: Path) -> dict[str, str]:
    """{ContentID: neues Genre} aus der Liste; bricht bei kaputten Zeilen ab."""
    if not path.is_file():
        sys.exit(f"Fehler: Liste '{path}' nicht gefunden.")
    fixes: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as file:
        for line_no, row in enumerate(csv.DictReader(file, delimiter="\t"), start=2):
            content_id = (row.get("ContentID") or "").strip()
            genre = " ".join((row.get("Genre") or "").split())
            if not content_id or not genre:
                sys.exit(f"Fehler: Zeile {line_no} in '{path.name}' braucht ContentID und Genre.")
            if fixes.get(content_id, genre) != genre:
                sys.exit(f"Fehler: Song {content_id} steht mit verschiedenen Genres in '{path.name}'.")
            fixes[content_id] = genre
    return fixes


def apply_fixes(db: MasterDatabase, fixes: dict[str, str], dry_run: bool) -> int:
    """Setzt die Genres; gibt die Anzahl geänderter Songs zurück."""
    mark = "~" if dry_run else "✓"
    changed = 0
    for content_id, genre in fixes.items():
        content = db.get_content(ID=content_id)
        if content is None:
            print(f"[!] Song {content_id} nicht in Rekordbox – übersprungen.")
            continue
        old = clean_genre(content.Genre.Name if content.Genre else None)
        if old == genre:
            continue
        print(f"[{mark}] {content.Title}: {old} ➔ {genre}")
        changed += 1
        if not dry_run:
            content.GenreID = get_or_add(db, "genre", genre)
    return changed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rekordbox: falsche Genres anhand einer Liste korrigieren.")
    parser.add_argument("--liste", type=Path, default=DEFAULT_FIXES, help="Tabelle mit ContentID und Genre")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    fixes = read_fixes(args.liste)
    db = MasterDatabase()
    try:
        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")
        changed = apply_fixes(db, fixes, args.dry_run)
        if args.dry_run:
            print(f"\nProbelauf – würde {changed} Genres ändern. Nichts wurde geändert.")
            return
        db.commit()
        print(f"\nFertig! {changed} Genres geändert. Jetzt neu einsortieren: python sort_rekordbox_playlist.py")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
