"""Prüft das Beatgrid und schiebt es auf die Kicks, wenn Rekordbox es versetzt gesetzt hat.

Läuft in update_tracks.py direkt vor den Hot Cues, denn die liegen auf dem Beatgrid.

Welche Songs?
    - ohne Option: nur die neuen Songs in "Tracks/Neu"
    - mit --bestehende: zusätzlich alle Songs in "Tracks/All"

Wie wird gemessen?
    An der Rekordbox-Wellenform (PWV7) – sie hat dieselbe Zeitachse wie das Beatgrid, auch bei MP3s, die
    andere Decoder um einige Millisekunden versetzt ausgeben. Über alle Beats gemittelt ergibt das den
    Versatz auf wenige Millisekunden genau.

Was wird geändert?
    Nur ein eindeutiger, im ganzen Song gleicher Versatz: alle Beats wandern um dieselbe Zeit. BPM, Taktanfang
    (die "1") und Phrasen bleiben. Abweichungen bis MAX_ALIGNED_MS gelten als richtig.

Was wird nur gemeldet?
    - Versatz um etwa einen halben oder viertel Beat: könnte auch ein Offbeat-Bass sein.
    - Songs mit vorhandenen Markierungen (Cues, Loops): die lägen sonst neben dem neuen Grid.
    - Songs ohne klaren Kick oder mit wegdriftendem Grid (falsche BPM): nicht eindeutig messbar.

Rekordbox muss zum Schreiben geschlossen sein. Geändert werden nur die Analysedateien (ANLZ), vorher werden
sie nach BACKUP_DIR/_Beatgrid kopiert. master.db bleibt unberührt. Mehrfach ausführen ist ungefährlich.

Beispiele:
    python fix_beatgrid.py --dry-run
    python fix_beatgrid.py
    python fix_beatgrid.py --bestehende --dry-run
"""
import argparse
import shutil
import struct
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from audio_convert import BACKUP_DIR
from auto_hot_cues import anlz_cue_count, select_songs
from check_analysis import is_analysed, is_local_file, song_label
from genre_config import FOLDER_NAME, NEW_PLAYLIST_NAME, PLAYLIST_NAME
from sort_rekordbox_playlist import find_folder

# ==========================================
# KONFIGURATION
# ==========================================
GRID_BACKUP_DIR = BACKUP_DIR / "_Beatgrid"
WAVEFORM_RATE = 150          # Messpunkte pro Sekunde in PWV7
MAX_ALIGNED_MS = 12          # bis hierhin gilt das Grid als richtig
MIN_BEATS = 64               # kürzere Songs sind nicht verlässlich messbar
PHASE_STEPS = 96             # Auflösung innerhalb eines Beats
SEGMENTS = 8                 # der Song wird in so viele Abschnitte geteilt …
MIN_AGREEING_SEGMENTS = 7    # … und so viele müssen denselben Versatz zeigen
MIN_PROMINENCE = 6.0         # Anschlag im Verhältnis zum Durchschnitt des Beats
MAX_ONSET_AT_GRID = 0.5      # stärkerer Anschlag auf dem Grid -> Grid könnte doch stimmen
MUSICAL_OFFSETS = (0.25, 0.5)
MUSICAL_TOLERANCE = 0.06     # in Beats
MAX_CLAMP_MS = 50            # so weit darf der erste Beat vor den Songanfang rutschen (wird dann 0)

ALIGNED, SHIFTED = "richtig", "versetzt"
CHECK_MANUALLY = "um etwa einen halben/viertel Beat versetzt (oder Offbeat-Bass) – bitte in Rekordbox prüfen"
UNCLEAR = "nicht eindeutig messbar"
MARKED = "versetzt, hat aber schon Markierungen – bitte in Rekordbox prüfen"
NOT_ANALYSED = "Stream oder nicht analysiert"
UNREADABLE = "Analysedateien nicht lesbar"
LISTED_STATUSES = (CHECK_MANUALLY, MARKED, UNREADABLE)


@dataclass(frozen=True)
class GridCheck:
    status: str
    shift_ms: int = 0        # so weit muss das Grid verschoben werden


@dataclass(frozen=True)
class GridPlan:
    content: object
    check: GridCheck
    paths: tuple[Path, ...] = ()


# ==========================================
# MESSEN
# ==========================================
def onset_matrix(loudness: np.ndarray, beat_times: np.ndarray, phases: np.ndarray, beat_s: float) -> np.ndarray:
    """Anschlagstärke (Lautstärke-Anstieg) je Beat (Zeile) und Position im Beat (Spalte)."""
    onsets = np.maximum(np.diff(loudness, prepend=loudness[0]), 0)
    positions = (beat_times[:, None] + phases * beat_s) * WAVEFORM_RATE
    return np.interp(positions, np.arange(len(onsets)), onsets, left=0, right=0)


def measure_grid(loudness: np.ndarray, beat_times: np.ndarray) -> GridCheck:
    """Vergleicht das Beatgrid (Sekunden) mit den Anschlägen in der Wellenform."""
    if len(beat_times) < MIN_BEATS or len(loudness) == 0:
        return GridCheck(UNCLEAR)
    beat_s = float(np.median(np.diff(beat_times)))
    phases = np.arange(PHASE_STEPS) / PHASE_STEPS - 0.5
    matrix = onset_matrix(np.asarray(loudness, dtype=np.float64), beat_times, phases, beat_s)
    profile = matrix.mean(axis=0)
    peak = int(profile.argmax())
    if beat_s <= 0 or profile[peak] <= 0:
        return GridCheck(UNCLEAR)

    tolerance = MAX_ALIGNED_MS / 1000 / beat_s
    segment_peaks = np.array([phases[part.mean(axis=0).argmax()] for part in np.array_split(matrix, SEGMENTS)])
    distances = np.abs((segment_peaks - phases[peak] + 0.5) % 1 - 0.5)
    if (distances <= tolerance).sum() < MIN_AGREEING_SEGMENTS or profile[peak] < MIN_PROMINENCE * profile.mean():
        return GridCheck(UNCLEAR)

    offset = float(phases[peak])
    if abs(offset) <= tolerance:
        return GridCheck(ALIGNED)
    if profile[np.abs(phases) <= tolerance].max() >= MAX_ONSET_AT_GRID * profile[peak]:
        return GridCheck(UNCLEAR)
    if any(abs(abs(offset) - musical) < MUSICAL_TOLERANCE for musical in MUSICAL_OFFSETS):
        return GridCheck(CHECK_MANUALLY)
    return GridCheck(SHIFTED, round(offset * beat_s * 1000))


# ==========================================
# ANALYSEDATEIEN ÄNDERN
# ==========================================
def iter_tags(data: bytes) -> Iterator[tuple[bytes, int]]:
    """(Name, Startposition) aller Abschnitte einer ANLZ-Datei. Wirft ValueError, wenn sie beschädigt ist."""
    if len(data) < 12 or data[:4] != b"PMAI":
        raise ValueError("keine gültige Analysedatei")
    position, end = struct.unpack_from(">II", data, 4)
    if end != len(data):
        raise ValueError("Analysedatei ist unvollständig")
    while position < end:
        length = struct.unpack_from(">I", data, position + 8)[0] if position + 12 <= end else 0
        if length < 12 or position + length > end:
            raise ValueError("Analysedatei ist beschädigt")
        yield data[position:position + 4], position
        position += length


def beat_time_positions(data: bytes) -> list[int]:
    """Stellen, an denen Beat-Zeiten (ms, 4 Byte) stehen: PQTZ = jeder Beat, PQT2 = erster und letzter.

    Die Einzelwerte in PQT2 sind Bruchteile einer Millisekunde und bleiben bei ganzen Millisekunden gültig.
    """
    positions: list[int] = []
    for name, start in iter_tags(data):
        if name == b"PQTZ":
            count = struct.unpack_from(">I", data, start + 20)[0]
            positions += [start + 24 + 8 * index + 4 for index in range(count)]
        elif name == b"PQT2" and struct.unpack_from(">I", data, start + 40)[0] > 0:
            positions += [start + 28, start + 36]
    return positions


def shift_grid_bytes(data: bytes, shift_ms: int) -> bytes:
    """Dateiinhalt mit verschobenem Beatgrid; alle anderen Bytes bleiben gleich."""
    shifted = bytearray(data)
    for position in beat_time_positions(data):
        new_ms = struct.unpack_from(">I", data, position)[0] + shift_ms
        if new_ms < -MAX_CLAMP_MS:
            raise ValueError("Beat läge vor dem Songanfang")
        struct.pack_into(">I", shifted, position, max(new_ms, 0))
    return bytes(shifted)


def write_shifted_files(paths: list[Path], shift_ms: int, backup_dir: Path) -> None:
    """Verschiebt das Grid in allen Dateien eines Songs – oder in keiner. Originale liegen danach in backup_dir."""
    originals = {path: path.read_bytes() for path in paths}
    shifted = {path: shift_grid_bytes(data, shift_ms) for path, data in originals.items()}
    backup_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        shutil.copy2(path, backup_dir / path.name)
    try:
        for path, data in shifted.items():
            path.write_bytes(data)
    except OSError:
        for path, data in originals.items():
            path.write_bytes(data)
        raise


# ==========================================
# REKORDBOX LESEN
# ==========================================
def read_loudness(ex2) -> np.ndarray:
    """Summe der drei Frequenzbänder der Wellenform; ohne Wellenform leer."""
    if ex2 is None or "PWV7" not in ex2.tag_types:
        return np.zeros(0)
    wave = ex2.get_tag("PWV7").struct.content
    bands = np.frombuffer(bytes(wave.entries), dtype=np.uint8).reshape(-1, wave.len_entry_bytes)[:, :3]
    return bands.sum(axis=1, dtype=np.float64)


def plan_song(db: MasterDatabase, content) -> GridPlan:
    """Prüft einen Song. Liest nur."""
    if not is_local_file(content) or not is_analysed(content):
        return GridPlan(content, GridCheck(NOT_ANALYSED))
    try:
        dat, ext = db.read_anlz_file(content, "DAT"), db.read_anlz_file(content, "EXT")
        if dat is None or ext is None or "PQTZ" not in dat.tag_types:
            return GridPlan(content, GridCheck(NOT_ANALYSED))
        check = measure_grid(read_loudness(db.read_anlz_file(content, "2EX")), dat.get("PQTZ")[2])
        if check.status != SHIFTED:
            return GridPlan(content, check)
        if anlz_cue_count([dat, ext]) or db.get_cue(ContentID=content.ID).count():
            return GridPlan(content, GridCheck(MARKED, check.shift_ms))
        paths = tuple(Path(db.get_anlz_path(content, kind)) for kind in ("DAT", "EXT"))
        for path in paths:  # schon jetzt prüfen, damit der Probelauf dasselbe meldet
            shift_grid_bytes(path.read_bytes(), check.shift_ms)
        return GridPlan(content, check, paths)
    except Exception as error:  # kaputte/unbekannte Analyse -> lieber nichts anfassen
        print(f"[!] {song_label(content)}: {error}")
        return GridPlan(content, GridCheck(UNREADABLE))


# ==========================================
# AUSGABE
# ==========================================
def print_summary(plans: list[GridPlan], dry_run: bool) -> None:
    counts = Counter(plan.check.status for plan in plans)
    print()
    for status in LISTED_STATUSES:
        for plan in plans:
            if plan.check.status == status:
                offset = f" ({plan.check.shift_ms:+d} ms)" if plan.check.shift_ms else ""
                print(f"[!] {song_label(plan.content)}: {status}{offset}")
    print(f"[–] {counts[ALIGNED]} Songs: Beatgrid stimmt")
    for status in (UNCLEAR, NOT_ANALYSED):
        if counts[status]:
            print(f"[–] {counts[status]} Songs unverändert: {status}")
    if dry_run:
        print(f"\nProbelauf – würde bei {counts[SHIFTED]} Songs das Beatgrid korrigieren. Nichts wurde geändert.")
    else:
        print(f"\nFertig! Bei {counts[SHIFTED]} Songs das Beatgrid korrigiert.")


# ==========================================
# START
# ==========================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Beatgrid prüfen und bei Versatz auf die Kicks schieben.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts ändern")
    parser.add_argument("--bestehende", action="store_true",
                        help=f"Auch bestehende Songs aus '{PLAYLIST_NAME}' (nicht nur '{NEW_PLAYLIST_NAME}')")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        songs = select_songs(db, find_folder(db, FOLDER_NAME), args.bestehende)
        print(f"{len(songs)} Songs werden geprüft.\n")
        plans = [plan_song(db, content) for content in songs]
        backup_root = GRID_BACKUP_DIR / f"{datetime.now():%Y%m%d-%H%M%S}"
        for plan in plans:
            if plan.check.status != SHIFTED:
                continue
            if not args.dry_run:
                write_shifted_files(list(plan.paths), plan.check.shift_ms, backup_root / str(plan.content.ID))
            print(f"[{'~' if args.dry_run else '✓'}] {song_label(plan.content)}: "
                  f"Beatgrid um {plan.check.shift_ms:+d} ms verschoben")
        print_summary(plans, args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
