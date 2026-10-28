"""Ersetzt Beatport-Streams in deinen Sets durch die gekauften Songs aus "Tracks/All".

Streams lassen sich nicht auf USB exportieren ("[2] ... /v4/catalog/tracks/..."). Dieses Skript
tauscht in jedem Set aus SET_PLAYLISTS (genre_config.py) jeden Stream, für den es einen gekauften
Song gibt, an derselben Position gegen den gekauften Song aus. Die Zuordnung ist dieselbe wie in
copy_cues_from_streams.py (Titel, Länge, Künstler) – die Cues hat der gekaufte Song von dort schon.

Gibt es keine identische gekaufte Version, gilt die feste Zuordnung MANUAL_STREAM_REPLACEMENTS
aus genre_config.py (Beatport-ID -> Dateiname).
Streams ohne gekauften Song bleiben im Set und werden aufgelistet.
Ist der gekaufte Song schon im Set, bleibt der Stream ebenfalls stehen (keine Doppelten).

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python replace_streams_in_sets.py --dry-run
    python replace_streams_in_sets.py
"""
import argparse
import sys
from datetime import datetime
from uuid import uuid4

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb import models
from pyrekordbox.utils import get_rekordbox_pid

from copy_cues_from_streams import STREAM_FILE_TYPE, find_purchase, normalize_title
from genre_config import FOLDER_NAME, MANUAL_STREAM_REPLACEMENTS, PLAYLIST_NAME, SET_PLAYLISTS
from move_sets_to_tracks import find_set
from sort_rekordbox_playlist import backup_database, find_folder, load_songs


def beatport_id(stream) -> str:
    """Beatport-ID aus dem Stream-Pfad /v4/catalog/tracks/<ID>/."""
    return (stream.FolderPath or "").strip("/").rsplit("/", 1)[-1]


def manual_purchase(stream, files_by_name: dict[str, object]):
    """Eigene Datei aus MANUAL_STREAM_REPLACEMENTS, sonst None."""
    filename = MANUAL_STREAM_REPLACEMENTS.get(beatport_id(stream))
    return files_by_name.get(filename) if filename else None


def plan_replacements(playlist, purchases: list[tuple[str, object]],
                      files_by_name: dict[str, object]) -> tuple[list[tuple], list[str]]:
    """Gibt ([(Eintrag, gekaufter Song, feste Zuordnung?)], [Streams ohne Ersatz mit Grund]) zurück."""
    in_set = {entry.ContentID for entry in playlist.Songs}
    pairs, missing = [], []
    for entry in sorted(playlist.Songs, key=lambda e: e.TrackNo):
        stream = entry.Content
        if stream is None or stream.FileType != STREAM_FILE_TYPE:
            continue
        purchase, reason = find_purchase(stream, purchases)
        is_manual = purchase is None and manual_purchase(stream, files_by_name) is not None
        if is_manual:
            purchase = manual_purchase(stream, files_by_name)
        if purchase is None:
            missing.append(f"{stream.Title}: {reason}")
        elif str(purchase.ID) in in_set:
            missing.append(f"{stream.Title}: '{purchase.Title}' ist schon im Set – Stream bitte von Hand löschen")
        else:
            in_set.add(str(purchase.ID))
            pairs.append((entry, purchase, is_manual))
    return pairs, missing


def replace_entry(db: MasterDatabase, entry, purchase) -> None:
    """Ersetzt einen Set-Eintrag durch einen neuen Eintrag mit dem gekauften Song (gleiche Position).

    Bewusst ohne db.remove_from_playlist: das committet intern und würde Positionen verschieben.
    """
    now = datetime.now()
    db.delete(entry)
    db.add(models.DjmdSongPlaylist.create(
        ID=str(uuid4()),
        PlaylistID=str(entry.PlaylistID),
        ContentID=str(purchase.ID),
        TrackNo=entry.TrackNo,
        UUID=str(uuid4()),
        created_at=now,
        updated_at=now,
    ))


def files_by_filename(songs: list) -> dict[str, object]:
    """Dateiname -> Song (ohne Streams); meldet Einträge aus MANUAL_STREAM_REPLACEMENTS, die fehlen."""
    by_name = {s.FileNameL: s for s in songs if s.FileType != STREAM_FILE_TYPE and s.FileNameL}
    for filename in MANUAL_STREAM_REPLACEMENTS.values():
        if filename not in by_name:
            print(f"[!] Feste Zuordnung: '{filename}' ist nicht in '{FOLDER_NAME}/{PLAYLIST_NAME}'.")
    return by_name


def process_sets(db: MasterDatabase, purchases: list[tuple[str, object]],
                 files_by_name: dict[str, object], dry_run: bool) -> tuple[int, int]:
    """Ersetzt Streams in allen Sets. Gibt (ersetzt, verbleibende Streams) zurück."""
    replaced = remaining = 0
    for name in SET_PLAYLISTS:
        playlist = find_set(db, name)
        if playlist is None:
            continue
        pairs, missing = plan_replacements(playlist, purchases, files_by_name)
        print(f"\n== {name}: {len(pairs)} ersetzen, {len(missing)} Streams bleiben")
        for entry, purchase, is_manual in pairs:
            note = " (feste Zuordnung, andere Version – keine Cues)" if is_manual else ""
            print(f"  [{'~' if dry_run else '✓'}] {entry.TrackNo:>3}. {entry.Content.Title} ➔ {purchase.Title}{note}")
            if not dry_run:
                replace_entry(db, entry, purchase)
        for line in missing:
            print(f"  [–] {line}")
        replaced += len(pairs)
        remaining += len(missing)
    return replaced, remaining


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Beatport-Streams in Sets durch gekaufte Songs ersetzen.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        songs = load_songs(db, find_folder(db, FOLDER_NAME), PLAYLIST_NAME)
        purchases = [(normalize_title(s.Title), s) for s in songs if s.FileType != STREAM_FILE_TYPE]

        if not args.dry_run:
            print(f"Backup: {backup_database(db)}")
        replaced, remaining = process_sets(db, purchases, files_by_filename(songs), args.dry_run)

        if args.dry_run:
            print(f"\nProbelauf – würde {replaced} Streams ersetzen, {remaining} bleiben. Nichts wurde geändert.")
            return
        db.commit()
        print(f"\nFertig! {replaced} Streams ersetzt, {remaining} Streams bleiben (siehe [–]).")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
