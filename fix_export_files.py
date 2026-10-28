"""Repariert eigene Dateien, die beim USB-Export fehlschlagen.

1. Getarnte AAC-Dateien: Endung ".mp3", Inhalt aber MP4/AAC (Export-Fehler [2]).
   Es wird daneben eine echte ".m4a" ohne den vorangestellten ID3-Tag geschrieben, der
   Rekordbox-Eintrag zeigt danach darauf (Cues, Analyse und Wiedergabelisten bleiben).
   Die alte ".mp3" bleibt liegen – du kannst sie danach löschen.
2. Fehlende Dateien (Export-Fehler [1]): Gibt es in Rekordbox einen zweiten Eintrag mit
   demselben Dateinamen, dessen Datei existiert, wird der kaputte Eintrag in deinen Sets
   (SET_PLAYLISTS) an derselben Position durch diesen ersetzt. Cues werden mit übernommen,
   wenn der Ersatz noch keine hat.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python fix_export_files.py --dry-run
    python fix_export_files.py
"""
import argparse
import sys
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb import models
from pyrekordbox.utils import get_rekordbox_pid

from copy_cues_from_streams import STREAM_FILE_TYPE, copy_cues
from genre_config import SET_PLAYLISTS
from replace_streams_in_sets import replace_entry
from sort_rekordbox_playlist import backup_database

M4A_FILE_TYPE = 4        # Rekordbox-Dateityp für .m4a
ID3_HEADER_SIZE = 10     # ID3v2: 10 Byte Kopf (+ 10 Byte Fuß, falls Flag gesetzt)
ID3_FOOTER_FLAG = 0x10


# ==========================================
# GETARNTE AAC-DATEIEN
# ==========================================
def mp4_offset(path: Path) -> int | None:
    """Position, an der die MP4-Daten beginnen, wenn die Datei MP4 ist (ggf. hinter ID3), sonst None."""
    with path.open("rb") as file:
        header = file.read(ID3_HEADER_SIZE)
        offset = 0
        if header[:3] == b"ID3":
            size = 0
            for byte in header[6:10]:  # "syncsafe": 7 Bit pro Byte
                size = (size << 7) | (byte & 0x7F)
            offset = ID3_HEADER_SIZE + size + (ID3_HEADER_SIZE if header[5] & ID3_FOOTER_FLAG else 0)
        file.seek(offset + 4)
        return offset if file.read(4) == b"ftyp" else None


def find_disguised_mp4(contents: list) -> list[tuple]:
    """[(Song, MP4-Start)] für alle vorhandenen ".mp3"-Dateien, die eigentlich MP4 sind."""
    found = []
    for content in contents:
        path = Path(content.FolderPath or "")
        if path.suffix.lower() == ".mp3" and path.is_file():
            offset = mp4_offset(path)
            if offset is not None:
                found.append((content, offset))
    return found


def fix_disguised_mp4(db: MasterDatabase, content, offset: int, dry_run: bool) -> bool:
    """Schreibt die .m4a und verknüpft den Rekordbox-Eintrag neu. Gibt True bei Erfolg zurück."""
    old_path = Path(content.FolderPath)
    new_path = old_path.with_suffix(".m4a")
    expected_size = old_path.stat().st_size - offset
    # Eine .m4a aus einem abgebrochenen Lauf (gleiche Größe) wird wiederverwendet.
    if new_path.exists() and new_path.stat().st_size != expected_size:
        print(f"[!] {old_path.name}: '{new_path.name}' gibt es schon (andere Datei) – übersprungen.")
        return False
    print(f"[{'~' if dry_run else '✓'}] {old_path.name} ➔ {new_path.name} (AAC, als .m4a neu verknüpft)")
    if dry_run:
        return True
    if not new_path.exists():
        new_path.write_bytes(old_path.read_bytes()[offset:])
    # Schreibt die ANLZ-Dateien sofort, die Datenbank erst mit db.commit() am Ende.
    db.update_content_path(content, new_path, save=True, commit=False)
    content.FileType = M4A_FILE_TYPE
    return True


# ==========================================
# FEHLENDE DATEIEN
# ==========================================
def playlist_entries(db: MasterDatabase, content) -> list:
    """Einträge des Songs in deinen Sets (SET_PLAYLISTS); andere Wiedergabelisten bleiben unberührt."""
    entries = db.query(models.DjmdSongPlaylist).filter_by(ContentID=str(content.ID)).all()
    return [e for e in entries if db.get_playlist(ID=e.PlaylistID).Name in SET_PLAYLISTS]


def find_missing(db: MasterDatabase, contents: list) -> list[tuple]:
    """[(kaputter Song, Ersatz oder None)] für fehlende Dateien, die in Wiedergabelisten stehen."""
    existing_by_name: dict[str, list] = {}
    missing = []
    for content in contents:
        if Path(content.FolderPath or "").is_file():
            existing_by_name.setdefault(content.FileNameL, []).append(content)
        elif playlist_entries(db, content):
            missing.append(content)
    result = []
    for content in missing:
        candidates = existing_by_name.get(content.FileNameL, [])
        result.append((content, candidates[0] if len(candidates) == 1 else None))
    return result


def fix_missing(db: MasterDatabase, broken, replacement, dry_run: bool) -> int:
    """Ersetzt den kaputten Song in allen Wiedergabelisten. Gibt die Anzahl ersetzter Einträge zurück."""
    if replacement is None:
        print(f"[–] {broken.FileNameL}: Datei fehlt, kein eindeutiger Ersatz – bitte in Rekordbox neu verknüpfen.")
        return 0
    broken_cues = db.get_cue(ContentID=broken.ID).count()
    if broken_cues and not db.get_cue(ContentID=replacement.ID).count():
        # Gleicher Dateiname = gleiche Datei, daher Cues ohne Versatz übernehmen.
        print(f"[{'~' if dry_run else '✓'}] {broken.FileNameL}: {broken_cues} Cues werden mit übernommen")
        if not dry_run:
            copy_cues(db, broken, replacement, 0.0)

    count = 0
    for entry in playlist_entries(db, broken):
        playlist = db.get_playlist(ID=entry.PlaylistID)
        if any(song.ContentID == str(replacement.ID) for song in playlist.Songs):
            print(f"[–] {broken.FileNameL} in '{playlist.Name}': Ersatz ist schon drin – bitte von Hand löschen.")
            continue
        print(f"[{'~' if dry_run else '✓'}] {broken.FileNameL} in '{playlist.Name}' (Platz {entry.TrackNo}) "
              f"➔ {Path(replacement.FolderPath).parent}")
        if not dry_run:
            replace_entry(db, entry, replacement)
        count += 1
    return count


# ==========================================
# ABLAUF
# ==========================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Eigene Dateien reparieren, die beim USB-Export fehlschlagen.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        contents = [c for c in db.get_content().all() if c.FileType != STREAM_FILE_TYPE and c.FolderPath]
        disguised = find_disguised_mp4(contents)
        missing = find_missing(db, contents)
        if not args.dry_run and (disguised or missing):
            print(f"Backup: {backup_database(db)}\n")

        print(f"== Getarnte AAC-Dateien (.mp3): {len(disguised)}")
        converted = sum(fix_disguised_mp4(db, c, offset, args.dry_run) for c, offset in disguised)
        print(f"\n== Fehlende Dateien in Wiedergabelisten: {len(missing)}")
        replaced = sum(fix_missing(db, broken, repl, args.dry_run) for broken, repl in missing)

        if args.dry_run:
            print(f"\nProbelauf – würde {converted} Dateien umwandeln und {replaced} Einträge ersetzen. "
                  "Nichts wurde geändert.")
            return
        db.commit()
        print(f"\nFertig! {converted} Dateien umgewandelt, {replaced} Einträge ersetzt.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
