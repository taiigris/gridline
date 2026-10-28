"""Wandelt alle FLAC-Songs in Rekordbox in AIFF um, damit sie auch auf alten CDJs laufen.

Der Rekordbox-Eintrag bleibt derselbe und zeigt danach auf die .aiff. Dadurch bleiben
Hot Cues, Memory Cues, Loops, Beatgrid, Analyse und alle Wiedergabelisten erhalten.
Pro Song:
    1. afconvert schreibt die .aiff in denselben Ordner (Tags und Cover werden übernommen).
    2. Das Audio wird gegen die FLAC geprüft (muss Sample für Sample identisch sein).
    3. Der Eintrag wird neu verknüpft. Aus den Analysedateien wird der FLAC-eigene
       Seek-Index (PVB2) entfernt, den AIFF-Analysen nicht haben.
    4. Erst nach dem Speichern wird die FLAC nach BACKUP_DIR verschoben (nicht gelöscht).

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert, die
Analysedateien jedes Songs landen vor der Änderung in BACKUP_DIR/_Analyse/<ID>/.

Beispiele:
    python convert_flac_to_aiff.py --dry-run
    python convert_flac_to_aiff.py --limit 3     # erst mal nur 3 Songs zum Testen
    python convert_flac_to_aiff.py
"""
import argparse
import shutil
import sys
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb.models import FileType
from pyrekordbox.utils import get_rekordbox_pid

from audio_convert import BACKUP_DIR, backup_path, move_to_backup, read_tags, to_aiff
from sort_rekordbox_playlist import backup_database

ANLZ_BACKUP_DIR = BACKUP_DIR / "_Analyse"
FLAC_ONLY_ANLZ_TAG = "PVB2"   # Seek-Index, den Rekordbox nur für FLAC schreibt
DEFAULT_BIT_DEPTH = 16


# ==========================================
# REKORDBOX
# ==========================================
def relink(db: MasterDatabase, content, aiff: Path) -> None:
    """Verknüpft den Eintrag mit der AIFF (Cues etc. bleiben, da sie am Eintrag hängen)."""
    if not content.AnalysisDataPath:  # noch nicht analysiert: keine Analysedateien
        db.update_content_path(content, aiff, save=False, commit=False)
    else:
        relink_analysis(db, content, aiff)
    content.FileType = FileType.AIFF
    content.FileSize = aiff.stat().st_size
    content.BitRate = read_tags(aiff).bit_rate


def relink_analysis(db: MasterDatabase, content, aiff: Path) -> None:
    """Sichert die Analysedateien, setzt darin den neuen Pfad und entfernt den FLAC-Seek-Index."""
    anlz_backup = ANLZ_BACKUP_DIR / str(content.ID)
    anlz_backup.mkdir(parents=True, exist_ok=True)
    for anlz_path in db.read_anlz_files(content.ID):
        shutil.copy2(anlz_path, anlz_backup / Path(anlz_path).name)

    # Schreibt die ANLZ-Dateien sofort, die Datenbank erst mit db.commit().
    db.update_content_path(content, aiff, save=True, commit=False)
    for anlz_path, anlz in db.read_anlz_files(content.ID).items():
        if FLAC_ONLY_ANLZ_TAG in anlz.tag_types:
            anlz.tags = [tag for tag in anlz.tags if tag.type != FLAC_ONLY_ANLZ_TAG]
            anlz.save(anlz_path)


def convert_track(db: MasterDatabase, content, dry_run: bool) -> bool:
    """Wandelt einen Song um und speichert sofort. Gibt True bei Erfolg zurück."""
    flac = Path(content.FolderPath)
    aiff = flac.with_suffix(".aiff")
    if not flac.is_file():
        print(f"[–] {flac.name}: Datei fehlt – übersprungen.")
        return False
    if backup_path(flac).exists():
        print(f"[!] {flac.name}: liegt schon in {BACKUP_DIR} – übersprungen.")
        return False
    print(f"[{'~' if dry_run else '✓'}] {flac.name} ➔ {aiff.name}", flush=True)
    if dry_run:
        return True

    try:
        to_aiff(flac, content.BitDepth or DEFAULT_BIT_DEPTH)
        relink(db, content, aiff)
        db.commit()
    except Exception as error:
        db.rollback()
        print(f"    Fehler: {error} – FLAC bleibt in Rekordbox verknüpft.")
        return False

    move_to_backup(flac)
    return True


# ==========================================
# ABLAUF
# ==========================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="FLAC-Songs in Rekordbox verlustfrei in AIFF umwandeln.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts ändern")
    parser.add_argument("--limit", type=int, help="Nur die ersten N Songs umwandeln (zum Testen)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        flacs = [c for c in db.get_content().all() if c.FileType == FileType.FLAC and c.FolderPath]
        flacs = sorted(flacs, key=lambda c: c.FolderPath)[:args.limit]
        print(f"== FLAC-Songs: {len(flacs)}")
        if not flacs:
            return
        if not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")

        converted = sum(convert_track(db, c, args.dry_run) for c in flacs)
        if args.dry_run:
            print(f"\nProbelauf – würde {converted} Songs umwandeln. Nichts wurde geändert.")
            return
        print(f"\nFertig! {converted} Songs umgewandelt, {len(flacs) - converted} übersprungen. "
              f"Die FLACs liegen in {BACKUP_DIR}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
