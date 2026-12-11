"""Sortiert die Rekordbox-Wiedergabeliste "All" nach Genre und BPM.

Ergebnis im Rekordbox-Ordner "Tracks":
    Tracks/
        All                     (bleibt unverändert)
        Neu                     (Songs, die seit dem letzten Leeren neu einsortiert wurden)
        Afro House/             (Ordner, wenn das Genre genug Songs hat)
            Alle
            120-123 BPM
            124-126 BPM
            ...
        Trance                  (kleines Genre: nur eine Wiedergabeliste)

Die Genre- und BPM-Listen werden bei jedem Lauf mit "All" abgeglichen:
fehlende Songs kommen dazu, Songs aus "All", die nicht (mehr) passen, fliegen raus.
"Neu" bekommt zusätzlich alle Songs, die in diesem Lauf zum ersten Mal einsortiert werden.
Aus "Neu" wird nie automatisch etwas entfernt – leeren mit --neu-leeren (oder von Hand).
Songs, die du von außerhalb von "All" hineinziehst, bleiben drin.
Eigene Ordner/Wiedergabelisten mit anderen Namen werden nie angefasst oder gelöscht.
Einstellungen stehen in genre_config.py. Rekordbox muss zum Schreiben geschlossen sein.

Beispiele:
    python sort_rekordbox_playlist.py --dry-run
    python sort_rekordbox_playlist.py
    python sort_rekordbox_playlist.py --neu-leeren
"""
import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from genre_config import (
    ALL_IN_GENRE_NAME,
    BPM_RANGES,
    FOLDER_NAME,
    GENRE_GROUPS,
    MIN_SONGS_FOR_BPM_SPLIT,
    MIN_SONGS_PER_BPM_PLAYLIST,
    NEW_PLAYLIST_NAME,
    PLAYLIST_NAME,
    SETS_FOLDER_NAME,
    UNKNOWN_BPM,
    UNKNOWN_GENRE,
)
from profiles import owned_profile_folder_names

# Wird von check_analysis.py gepflegt; steht hier, damit beide Skripte denselben Namen nutzen
UNANALYSED_PLAYLIST_NAME = "Nicht analysiert"

GENRE_LOOKUP = {
    genre.casefold(): group for group, genres in GENRE_GROUPS.items() for genre in genres
}


# ==========================================
# GENRE & BPM
# ==========================================
def clean_genre(name: str | None) -> str:
    """Entfernt überflüssige Leerzeichen; leeres Genre -> UNKNOWN_GENRE."""
    cleaned = " ".join((name or "").split())
    return cleaned or UNKNOWN_GENRE


def main_genre(genre: str) -> str:
    """Ordnet ein Rekordbox-Genre seinem Hauptgenre aus GENRE_GROUPS zu."""
    return GENRE_LOOKUP.get(genre.casefold(), genre)


def bpm_range_name(content) -> str:
    """Name des BPM-Bereichs eines Songs (Rekordbox speichert BPM * 100)."""
    bpm = round((content.BPM or 0) / 100)
    for name, low, high in BPM_RANGES:
        if low <= bpm <= high:
            return name
    return UNKNOWN_BPM


def group_by_genre(songs: list) -> dict[str, list]:
    """Gruppiert Songs nach Hauptgenre (Reihenfolge bleibt erhalten)."""
    groups: dict[str, list] = {}
    # Groß-/Kleinschreibung zusammenführen: 'TECH HOUSE' landet bei 'Tech House'
    genre_spelling: dict[str, str] = {}
    for content in songs:
        genre = main_genre(clean_genre(content.Genre.Name if content.Genre else None))
        if genre not in GENRE_GROUPS and genre.casefold() not in genre_spelling:
            print(f"[i] Genre '{genre}' ist keinem Hauptgenre zugeordnet – eigene Wiedergabeliste.")
        genre = genre_spelling.setdefault(genre.casefold(), genre)
        groups.setdefault(genre, []).append(content)
    return groups


def genres_to_sync(groups: dict[str, list], profile_names: set[str] = frozenset()) -> list[str]:
    """Hauptgenres, deren Listen abgeglichen werden – sortiert, ohne reservierte Listennamen.

    'Unbekanntes Genre' ist immer dabei: Haben alle Songs daraus inzwischen ein Genre, wird
    die Liste so trotzdem abgeglichen und die Songs fliegen dort raus.
    profile_names (casefold): Ordner eigener Profile – werden nie als Genre behandelt.
    """
    reserved = {PLAYLIST_NAME.casefold(), NEW_PLAYLIST_NAME.casefold()} | set(profile_names)
    names = {genre.casefold(): genre for genre in groups}
    names.setdefault(UNKNOWN_GENRE.casefold(), UNKNOWN_GENRE)
    return sorted((g for key, g in names.items() if key not in reserved), key=str.casefold)


def find_new_songs(groups: dict[str, list], known_ids: set[str], unknown_ids: set[str]) -> list:
    """Songs, die in diesem Lauf zum ersten Mal in ein Genre einsortiert werden.

    known_ids: Songs, die schon in einer Genre-Liste (außer 'Unbekanntes Genre') stehen.
    unknown_ids: Songs, die schon in 'Unbekanntes Genre' stehen. Bekommt so ein Song ein Genre,
    gilt er als neu; bleibt er ohne Genre, nicht (sonst käme er nach --neu-leeren immer wieder).
    """
    new_songs = []
    for genre, songs in groups.items():
        seen = known_ids | unknown_ids if genre.casefold() == UNKNOWN_GENRE.casefold() else known_ids
        new_songs.extend(c for c in songs if c.ID not in seen)
    return new_songs


def group_by_bpm(songs: list) -> dict[str, list]:
    """Gruppiert Songs nach BPM-Bereich (Reihenfolge von BPM_RANGES), ohne zu kleine Bereiche."""
    order = [name for name, _, _ in BPM_RANGES] + [UNKNOWN_BPM]
    groups: dict[str, list] = {name: [] for name in order}
    for content in songs:
        groups[bpm_range_name(content)].append(content)
    return {name: items for name, items in groups.items() if len(items) >= MIN_SONGS_PER_BPM_PLAYLIST}


# ==========================================
# REKORDBOX
# ==========================================
def find_folder(db: MasterDatabase, name: str):
    """Sucht genau einen Rekordbox-Ordner mit diesem Namen."""
    folders = [p for p in db.get_playlist(Name=name).all() if p.is_folder]
    if len(folders) != 1:
        sys.exit(f"Fehler: {len(folders)} Rekordbox-Ordner namens '{name}' gefunden, erwartet genau 1.")
    return folders[0]


def find_child(db: MasterDatabase, parent, name: str, is_folder: bool):
    """Sucht einen Ordner/eine Wiedergabeliste direkt in `parent` (None = noch nicht angelegt)."""
    if parent is None:
        return None
    for child in db.get_playlist(ParentID=parent.ID).all():
        if child.Name.casefold() == name.casefold() and bool(child.is_folder) == is_folder:
            return child
    return None


def load_songs(db: MasterDatabase, folder, name: str) -> list:
    """Liefert die Songs der Quell-Wiedergabeliste, ohne Duplikate, in Listen-Reihenfolge."""
    playlist = find_child(db, folder, name, is_folder=False)
    if playlist is None:
        sys.exit(f"Fehler: Keine Wiedergabeliste '{name}' im Ordner '{folder.Name}'.")
    if playlist.is_smart_playlist:
        sys.exit(f"Fehler: '{name}' ist eine intelligente Wiedergabeliste – wird nicht unterstützt.")

    entries = sorted(db.get_playlist_songs(PlaylistID=playlist.ID).all(), key=lambda e: e.TrackNo or 0)
    songs: dict[str, object] = {}
    for entry in entries:
        if entry.Content is not None:
            songs.setdefault(entry.Content.ID, entry.Content)
    return list(songs.values())


def ensure_folder(db: MasterDatabase, parent, name: str, dry_run: bool):
    """Gibt den Ordner zurück und legt ihn bei Bedarf an (im Probelauf: None)."""
    folder = find_child(db, parent, name, is_folder=True)
    if folder is not None or dry_run:
        return folder
    print(f"[+] Ordner angelegt: {name}")
    return db.create_playlist_folder(name, parent=parent)


def sync_playlist(db: MasterDatabase, parent, name: str, songs: list, all_ids: set[str],
                  dry_run: bool, label: str, playlist=None) -> int:
    """Gleicht eine Wiedergabeliste ab: fehlende Songs rein, unpassende Songs aus 'All' raus.

    Legt die Wiedergabeliste bei Bedarf an. Gibt die Anzahl hinzugefügter Songs zurück.
    """
    if playlist is None:
        playlist = find_child(db, parent, name, is_folder=False)
    if playlist is None and not songs:
        return 0

    wanted_ids = {c.ID for c in songs}
    entries = list(playlist.Songs) if playlist else []
    present_ids = {e.ContentID for e in entries}
    new_songs = [c for c in songs if c.ID not in present_ids]
    wrong = [e for e in entries if e.ContentID in all_ids and e.ContentID not in wanted_ids]
    if new_songs or wrong or playlist is None:
        removed = f" / -{len(wrong)}" if wrong else ""
        print(f"[{'~' if dry_run else '✓'}] {label}: +{len(new_songs)}{removed} Songs{'' if playlist else ' (neu)'}")

    if dry_run:
        return len(new_songs)
    # Achtung: pyrekordbox speichert bei remove_from_playlist sofort (interner commit).
    # Bei einem Abbruch hilft daher nur das Backup, nicht rollback().
    for entry in wrong:
        db.remove_from_playlist(playlist, entry)
    if playlist is None:
        playlist = db.create_playlist(name, parent=parent)
    for content in new_songs:
        db.add_to_playlist(playlist, content)
    return len(new_songs)


def sync_genre(db: MasterDatabase, tracks, genre: str, songs: list, all_ids: set[str], dry_run: bool) -> int:
    """Kleines Genre -> eine Wiedergabeliste; großes Genre -> Ordner mit 'Alle' + BPM-Listen.

    Ein bestehender Genre-Ordner bleibt, auch wenn das Genre geschrumpft ist – sonst würden
    seine Listen nicht mehr abgeglichen und behielten umsortierte Songs.
    """
    has_folder = find_child(db, tracks, genre, is_folder=True) is not None
    if len(songs) < MIN_SONGS_FOR_BPM_SPLIT and not has_folder:
        return sync_playlist(db, tracks, genre, songs, all_ids, dry_run, label=genre)

    # Eine frühere Genre-Wiedergabeliste wird als 'Alle' in den Genre-Ordner übernommen
    old_playlist = find_child(db, tracks, genre, is_folder=False)
    genre_folder = ensure_folder(db, tracks, genre, dry_run)
    all_playlist = find_child(db, genre_folder, ALL_IN_GENRE_NAME, is_folder=False)
    if old_playlist is not None and all_playlist is None:
        print(f"[→] Wiedergabeliste '{genre}' wird zu '{genre}/{ALL_IN_GENRE_NAME}'")
        if not dry_run:
            db.move_playlist(old_playlist, genre_folder)
            db.rename_playlist(old_playlist, ALL_IN_GENRE_NAME)
        all_playlist = old_playlist

    added = sync_playlist(db, genre_folder, ALL_IN_GENRE_NAME, songs, all_ids, dry_run,
                          label=f"{genre}/{ALL_IN_GENRE_NAME}", playlist=all_playlist)
    bpm_groups = group_by_bpm(songs)
    for bpm_name, _, _ in BPM_RANGES + [(UNKNOWN_BPM, 0, 0)]:
        # Auch bestehende BPM-Listen ohne passende Songs abgleichen (sie werden geleert, nicht gelöscht)
        added += sync_playlist(db, genre_folder, bpm_name, bpm_groups.get(bpm_name, []), all_ids,
                               dry_run, label=f"{genre}/{bpm_name}")
    return added


def playlist_song_ids(db: MasterDatabase, playlist) -> set[str]:
    """Song-IDs einer Wiedergabeliste bzw. aller Wiedergabelisten in einem Ordner (rekursiv)."""
    if not playlist.is_folder:
        return {entry.ContentID for entry in playlist.Songs}
    ids: set[str] = set()
    for child in db.get_playlist(ParentID=playlist.ID).all():
        ids |= playlist_song_ids(db, child)
    return ids


def sorted_song_ids(db: MasterDatabase, tracks, genres: list[str]) -> set[str]:
    """Song-IDs, die schon in einer Genre-Liste bzw. einem Genre-Ordner in 'Tracks' stehen."""
    names = {genre.casefold() for genre in genres}
    ids: set[str] = set()
    for child in db.get_playlist(ParentID=tracks.ID).all():
        if child.Name.casefold() in names:
            ids |= playlist_song_ids(db, child)
    return ids


def sync_new_playlist(db: MasterDatabase, tracks, new_songs: list, clear: bool, dry_run: bool) -> None:
    """Fügt neu einsortierte Songs zu 'Neu' hinzu; mit `clear` wird 'Neu' vorher geleert.

    Songs werden nie automatisch aus 'Neu' entfernt – das machst du selbst oder mit --neu-leeren.
    """
    mark = "~" if dry_run else "✓"
    playlist = find_child(db, tracks, NEW_PLAYLIST_NAME, is_folder=False)
    entries = list(playlist.Songs) if playlist else []
    if clear and entries:
        print(f"[{mark}] {NEW_PLAYLIST_NAME}: geleert (-{len(entries)} Songs)")
        if not dry_run:
            for entry in entries:
                db.delete(entry)  # alle Einträge weg -> keine Positionen nachzuziehen
            db.session.flush()
        entries = []

    present_ids = {entry.ContentID for entry in entries}
    to_add = [c for c in new_songs if c.ID not in present_ids]
    if not to_add:
        return
    print(f"[{mark}] {NEW_PLAYLIST_NAME}: +{len(to_add)} neue Songs")
    if dry_run:
        return
    if playlist is None:
        playlist = db.create_playlist(NEW_PLAYLIST_NAME, parent=tracks)
    for content in to_add:
        db.add_to_playlist(playlist, content)


def report_unmanaged(db: MasterDatabase, tracks, genres: list[str], profile_names: set[str] = frozenset()) -> None:
    """Zeigt Einträge in 'Tracks', die das Skript nicht (mehr) verwaltet – z. B. alte Genre-Listen."""
    other_lists = [PLAYLIST_NAME, NEW_PLAYLIST_NAME, SETS_FOLDER_NAME, UNANALYSED_PLAYLIST_NAME]
    managed = {name.casefold() for name in genres + other_lists} | set(profile_names)
    unmanaged = [c.Name for c in db.get_playlist(ParentID=tracks.ID).all() if c.Name.casefold() not in managed]
    if unmanaged:
        print(f"\n[i] Nicht vom Skript verwaltet (bleibt unverändert, ggf. selbst löschen): {', '.join(unmanaged)}")


def backup_database(db: MasterDatabase) -> Path:
    """Kopiert master.db mit Zeitstempel daneben."""
    db_file = Path(db.db_directory) / "master.db"
    backup = db_file.with_name(f"master.backup-sort-{datetime.now():%Y%m%d-%H%M%S}.db")
    shutil.copy2(db_file, backup)
    return backup


# ==========================================
# START
# ==========================================
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rekordbox: Wiedergabelisten nach Genre und BPM anlegen.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    parser.add_argument("--neu-leeren", action="store_true",
                        help=f"'{NEW_PLAYLIST_NAME}' vorher leeren (danach nur die Songs dieses Laufs)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    profile_names = owned_profile_folder_names()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        tracks = find_folder(db, FOLDER_NAME)
        songs = load_songs(db, tracks, PLAYLIST_NAME)
        groups = group_by_genre(songs)
        print(f"'{FOLDER_NAME}/{PLAYLIST_NAME}': {len(songs)} Songs in {len(groups)} Hauptgenres\n")

        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")

        all_ids = {c.ID for c in songs}
        genres = genres_to_sync(groups, profile_names)
        known_genres = [g for g in genres if g.casefold() != UNKNOWN_GENRE.casefold()]
        # Vor dem Einsortieren bestimmen, welche Songs neu in ein Genre kommen
        new_songs = find_new_songs(
            groups,
            known_ids=sorted_song_ids(db, tracks, known_genres),
            unknown_ids=sorted_song_ids(db, tracks, [UNKNOWN_GENRE]),
        )
        sync_new_playlist(db, tracks, new_songs, args.neu_leeren, args.dry_run)
        added = sum(
            sync_genre(db, tracks, genre, groups.get(genre, []), all_ids, args.dry_run) for genre in genres
        )
        report_unmanaged(db, tracks, genres, profile_names)

        if args.dry_run:
            print(f"\nProbelauf – würde {added} Einträge in Genre-Listen hinzufügen. Nichts wurde geändert.")
            return
        db.commit()
        print(f"\nFertig! {added} Einträge in Genre-Listen unter '{FOLDER_NAME}' hinzugefügt.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
