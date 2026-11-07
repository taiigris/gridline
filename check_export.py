"""Prüft vor dem USB-Export, ob alle Songs in "Tracks" auf dem XDJ-RX3 abspielbar sind, und behebt, was geht.

Der XDJ-RX3 (und ältere CDJs) spielt WAV/AIFF nur mit 16 oder 24 Bit und 44,1 bzw. 48 kHz.
Rekordbox exportiert z. B. 32-Bit-Float-WAVs trotzdem – auf dem Gerät gibt es dann eine Fehlermeldung.

Geprüft werden alle lokalen Songs im Ordner "Tracks" (inkl. Sets):
    - behebbar:       falsche Bit-Tiefe (z. B. 32 Bit Float) oder Samplerate bei WAV/AIFF/FLAC
                      ➔ wird in eine AIFF mit 24 Bit umgewandelt (Samplerate bleibt, wenn unterstützt,
                        sonst 48 kHz). Der Rekordbox-Eintrag zeigt danach auf die AIFF, Cues, Analyse und
                        Wiedergabelisten bleiben. Das Original wandert nach BACKUP_DIR (nie gelöscht).
    - nicht behebbar: Datei fehlt, ist nicht lesbar oder zu groß für FAT32 (≥ 4 GB) ➔ nur Hinweis.
Streams (Beatport, Spotify …) werden übersprungen.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.

Beispiele:
    python check_export.py --dry-run     # nur prüfen
    python check_export.py               # prüfen und beheben
"""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb import models
from pyrekordbox.utils import get_rekordbox_pid

from audio_convert import BACKUP_DIR, SUPPORTED_BIT_DEPTHS, backup_path, move_to_backup, read_tags, to_cdj_aiff
from check_analysis import collect_songs, is_local_file, song_label
from convert_flac_to_aiff import relink
from genre_config import FOLDER_NAME
from sort_rekordbox_playlist import backup_database, find_folder

DEVICE_NAME = "XDJ-RX3"
SUPPORTED_SAMPLE_RATES = {44100, 48000}
FALLBACK_SAMPLE_RATE = 48000
TARGET_BIT_DEPTH = 24
PCM_SUFFIXES = {".wav", ".aif", ".aiff", ".flac"}   # Bit-Tiefe und Samplerate frei wählbar
MAX_FILE_SIZE = 4 * 1024 ** 3 - 1                    # FAT32: größte Datei 4 GB - 1 Byte


@dataclass(frozen=True)
class Problem:
    reason: str
    fixable: bool


# ==========================================
# PRÜFUNG (nur Dateien, ohne Rekordbox)
# ==========================================
def check_file(path: Path) -> Problem | None:
    """Warum die Datei auf dem Gerät nicht läuft – oder None, wenn alles passt."""
    if not path.is_file():
        return Problem("Datei fehlt – in Rekordbox neu verknüpfen", fixable=False)
    if path.stat().st_size > MAX_FILE_SIZE:
        return Problem("größer als 4 GB – passt nicht auf einen FAT32-Stick", fixable=False)
    try:
        tags = read_tags(path)
    except Exception as error:  # mutagen wirft je nach Format eigene Fehler
        return Problem(f"Datei nicht lesbar ({error})", fixable=False)
    if not tags.sample_rate:
        return Problem("Datei nicht lesbar (kein Audio erkannt)", fixable=False)
    if path.suffix.lower() not in PCM_SUFFIXES:
        return None
    reasons = []
    if tags.bit_depth not in SUPPORTED_BIT_DEPTHS:
        reasons.append(f"{tags.bit_depth} Bit")
    if tags.sample_rate not in SUPPORTED_SAMPLE_RATES:
        reasons.append(f"{tags.sample_rate} Hz")
    if not reasons:
        return None
    return Problem(f"{' / '.join(reasons)} – spielt der {DEVICE_NAME} nicht ab", fixable=True)


def target_format(sample_rate: int) -> tuple[int, int]:
    """(Bit-Tiefe, Samplerate) für die reparierte Datei."""
    return TARGET_BIT_DEPTH, sample_rate if sample_rate in SUPPORTED_SAMPLE_RATES else FALLBACK_SAMPLE_RATE


def find_problems(songs: list) -> list[tuple[Path, list, Problem]]:
    """[(Datei, alle Songs mit dieser Datei, Problem)] – jede Datei nur einmal, in Listen-Reihenfolge."""
    by_path: dict[str, list] = {}
    for content in songs:
        if is_local_file(content):
            same_file = by_path.setdefault(content.FolderPath, [])
            if all(c.ID != content.ID for c in same_file):
                same_file.append(content)
    found = []
    for folder_path, contents in by_path.items():
        problem = check_file(Path(folder_path))
        if problem is not None:
            found.append((Path(folder_path), contents, problem))
    return found


# ==========================================
# BEHEBEN
# ==========================================
def fix_file(db: MasterDatabase, path: Path, dry_run: bool) -> bool:
    """Wandelt die Datei um und verknüpft alle Rekordbox-Einträge dazu neu. True bei Erfolg."""
    bit_depth, sample_rate = target_format(read_tags(path).sample_rate)
    if backup_path(path).exists():
        print(f"    [!] liegt schon in {BACKUP_DIR} – übersprungen.")
        return False
    print(f"    [{'~' if dry_run else '✓'}] ➔ AIFF {bit_depth} Bit / {sample_rate} Hz", flush=True)
    if dry_run:
        return True

    aiff = None
    try:
        aiff = to_cdj_aiff(path, bit_depth, sample_rate)
        # Alle Einträge mit dieser Datei, auch solche außerhalb von "Tracks"
        for content in db.query(models.DjmdContent).filter_by(FolderPath=str(path)).all():
            relink(db, content, aiff)
            content.BitDepth = bit_depth
            content.SampleRate = sample_rate
        db.commit()
    except Exception as error:
        db.rollback()
        if aiff is not None:
            aiff.unlink(missing_ok=True)
        print(f"    Fehler: {error} – Original bleibt in Rekordbox verknüpft.")
        return False

    move_to_backup(path)
    return True


# ==========================================
# ABLAUF
# ==========================================
def print_problem(path: Path, contents: list, problem: Problem) -> None:
    print(f"[{'•' if problem.fixable else '!'}] {song_label(contents[0])}\n"
          f"    {path.name}: {problem.reason}")


def print_summary(checked: int, fixed: int, fixable: int, unfixable: int, dry_run: bool) -> None:
    if fixable + unfixable == 0:
        print(f"Fertig! Alle {checked} Dateien in '{FOLDER_NAME}' laufen auf dem {DEVICE_NAME}.")
        return
    if dry_run:
        print(f"Probelauf – {fixable} Dateien würden umgewandelt. Nichts wurde geändert.")
    else:
        print(f"{fixed} von {fixable} Dateien umgewandelt. Die Originale liegen in {BACKUP_DIR}")
    if unfixable:
        print(f"[!] {unfixable} Dateien lassen sich nicht automatisch beheben (siehe oben, mit [!]). "
              f"Diese Songs werden auf dem {DEVICE_NAME} nicht laufen.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=f"Vor dem USB-Export prüfen, ob alle Songs auf dem {DEVICE_NAME} laufen, und beheben.")
    parser.add_argument("--dry-run", action="store_true", help="Nur prüfen, nichts ändern")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        songs = collect_songs(db, find_folder(db, FOLDER_NAME))
        checked = len({c.FolderPath for c in songs if is_local_file(c)})
        problems = find_problems(songs)
        fixable = [p for p in problems if p[2].fixable]
        print(f"'{FOLDER_NAME}': {checked} Dateien für den {DEVICE_NAME} geprüft, "
              f"{len(fixable)} behebbar, {len(problems) - len(fixable)} nicht behebbar\n")
        if fixable and not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")

        fixed = 0
        for path, contents, problem in problems:
            print_problem(path, contents, problem)
            if problem.fixable:
                fixed += fix_file(db, path, args.dry_run)
        print()
        print_summary(checked, fixed, len(fixable), len(problems) - len(fixable), args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
