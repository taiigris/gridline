"""Prüft das Beatgrid und schiebt es auf die Kicks, wenn Rekordbox es versetzt gesetzt hat.

Läuft in update_tracks.py direkt vor den Hot Cues, denn die liegen auf dem Beatgrid.

Welche Songs?
    - ohne Option: alle Songs in "Tracks/Neu" und "Tracks/All"
    - mit --nur-neu: nur die neuen Songs in "Tracks/Neu"

Wie wird gemessen?
    An der Rekordbox-Wellenform (PWV7) – sie hat dieselbe Zeitachse wie das Beatgrid, auch bei MP3s, die
    andere Decoder um einige Millisekunden versetzt ausgeben. Über alle Beats gemittelt ergibt das den
    Versatz auf wenige Millisekunden genau.
    Liegt der stärkste Anschlag einen halben oder viertel Beat daneben, entscheidet das Bass-Band: Sitzt dort
    der Kick auf dem Grid, ist nur die Offbeat-Hi-Hat lauter und das Grid stimmt. Fehlt er dort, ist es versetzt.

Was wird geändert?
    Alle Beats wandern um dieselbe Zeit. BPM und Phrasen bleiben. Abweichungen bis MAX_ALIGNED_MS gelten als
    richtig. Hot Cues, die noch genau so sind, wie Gridline sie gesetzt hat, wandern mit. Selbst gesetzte
    Cues und Loops bleiben, wo sie sind (und werden gemeldet).

Was bleibt unverändert?
    Songs ohne klaren Kick oder mit wegdriftendem Grid (falsche BPM). Eine falsch gesetzte "1" wird nicht erkannt.

Rekordbox muss zum Schreiben geschlossen sein. Vorher werden die Analysedateien nach BACKUP_DIR/_Beatgrid
kopiert und master.db gesichert. Mehrfach ausführen ist ungefährlich: korrigierte Grids gelten als richtig.

Beispiele:
    python fix_beatgrid.py --dry-run
    python fix_beatgrid.py
    python fix_beatgrid.py --nur-neu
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
from auto_hot_cues import anlz_cue_count, beat_ms, is_untouched_auto_cue, phrase_points, read_phrases, select_songs
from check_analysis import is_analysed, is_local_file, song_label
from copy_cues_from_streams import to_frame
from genre_config import FOLDER_NAME, NEW_PLAYLIST_NAME, PLAYLIST_NAME
from sort_rekordbox_playlist import backup_database, find_folder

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
MIN_SUPPORT = 0.75           # Anteil der Abschnitte mit Anschlag auf dem Grid, damit es als richtig gilt
SUPPORT_SEGMENTS = 16
BASS_DELAY_S = 0.008         # das Bass-Band der Wellenform steigt etwas später an
MAX_BASS_AT_GRID = 0.3       # schwächer -> auf dem Grid ist kein Kick
MIN_PROMINENCE = 6.0         # Anschlag im Verhältnis zum Durchschnitt des Beats
MAX_ONSET_AT_GRID = 0.5      # stärkerer Anschlag auf dem Grid -> Grid könnte doch stimmen
MUSICAL_OFFSETS = (0.25, 0.5)
MUSICAL_TOLERANCE = 0.06     # in Beats
MAX_CLAMP_MS = 50            # so weit darf der erste Beat vor den Songanfang rutschen (wird dann 0)

ALIGNED, SHIFTED = "richtig", "versetzt"
HALF_BEAT = 0.5
CHECK_MANUALLY = "vielleicht um einen halben/viertel Beat versetzt – bitte in Rekordbox prüfen"
UNCLEAR = "nicht eindeutig messbar"
MARKED = "versetzt, hat aber Cues in den Analysedateien – bitte in Rekordbox prüfen"
TOO_EARLY = "versetzt, der erste Beat läge aber vor dem Songanfang – bitte in Rekordbox prüfen"
NOT_ANALYSED = "Stream oder nicht analysiert"
UNREADABLE = "Analysedateien nicht lesbar"
LISTED_STATUSES = (CHECK_MANUALLY, MARKED, TOO_EARLY, UNREADABLE)


@dataclass(frozen=True)
class GridCheck:
    status: str
    shift_ms: int = 0        # so weit muss das Grid verschoben werden


@dataclass(frozen=True)
class GridPlan:
    content: object
    check: GridCheck
    paths: tuple[Path, ...] = ()
    cues: tuple = ()         # Gridline-Cues, die mitwandern
    own_cues: int = 0        # selbst gesetzte Cues, die bleiben


# ==========================================
# MESSEN
# ==========================================
def onset_matrix(loudness: np.ndarray, beat_times: np.ndarray, phases: np.ndarray, beat_s: float) -> np.ndarray:
    """Anschlagstärke (Lautstärke-Anstieg) je Beat (Zeile) und Position im Beat (Spalte)."""
    onsets = np.maximum(np.diff(loudness, prepend=loudness[0]), 0)
    positions = (beat_times[:, None] + phases * beat_s) * WAVEFORM_RATE
    return np.interp(positions, np.arange(len(onsets)), onsets, left=0, right=0)


def near_ratio(profile: np.ndarray, phases: np.ndarray, tolerance: float) -> float:
    """Anschlag auf dem Grid im Verhältnis zum stärksten Anschlag im Beat (0–1)."""
    strongest = profile.max()
    return float(profile[np.abs(phases) <= tolerance].max() / strongest) if strongest > 0 else 0.0


def is_supported(matrix: np.ndarray, phases: np.ndarray, tolerance: float) -> bool:
    """True, wenn fast überall im Song ein deutlicher Anschlag auf dem Grid liegt."""
    ratios = [near_ratio(part.mean(axis=0), phases, tolerance) for part in np.array_split(matrix, SUPPORT_SEGMENTS)]
    return sum(ratio >= MAX_ONSET_AT_GRID for ratio in ratios) >= MIN_SUPPORT * SUPPORT_SEGMENTS


def phase_distance(first, second):
    """Abstand zweier Positionen im Beat (0–0,5)."""
    return np.abs((first - second + 0.5) % 1 - 0.5)


def is_consistent(matrix: np.ndarray, phases: np.ndarray, tolerance: float) -> bool:
    """True, wenn es einen klaren Anschlag gibt, der im ganzen Song an derselben Stelle im Beat liegt."""
    profile = matrix.mean(axis=0)
    segment_peaks = np.array([phases[part.mean(axis=0).argmax()] for part in np.array_split(matrix, SEGMENTS)])
    agreeing = (phase_distance(segment_peaks, phases[profile.argmax()]) <= tolerance).sum()
    return agreeing >= MIN_AGREEING_SEGMENTS and profile.max() >= MIN_PROMINENCE * profile.mean()


def judge_musical_offset(bass: np.ndarray, phases: np.ndarray, offset: float, tolerance: float) -> str:
    """Halber/viertel Beat Versatz: Kick (Bass-Band) auf dem Grid -> Offbeat-Hi-Hat, sonst wirklich versetzt."""
    at_grid = near_ratio(bass, phases, tolerance)
    if at_grid >= MAX_ONSET_AT_GRID:
        return ALIGNED
    same_place = phase_distance(phases[bass.argmax()], offset) <= 2 * tolerance
    return SHIFTED if at_grid < MAX_BASS_AT_GRID and same_place else CHECK_MANUALLY


def measure_grid(bands: np.ndarray, beat_times: np.ndarray) -> GridCheck:
    """Vergleicht das Beatgrid (Sekunden) mit den Anschlägen in der Wellenform (Spalten: Bass, Mitten, Höhen)."""
    if len(beat_times) < MIN_BEATS or len(bands) == 0:
        return GridCheck(UNCLEAR)
    beat_s = float(np.median(np.diff(beat_times)))
    if beat_s <= 0:
        return GridCheck(UNCLEAR)
    phases = np.arange(PHASE_STEPS) / PHASE_STEPS - 0.5
    tolerance = MAX_ALIGNED_MS / 1000 / beat_s
    values = np.asarray(bands, dtype=np.float64)
    matrix = onset_matrix(values.sum(axis=1), beat_times, phases, beat_s)
    profile = matrix.mean(axis=0)
    if profile.max() <= 0:
        return GridCheck(UNCLEAR)

    offset = float(phases[profile.argmax()])
    consistent = is_consistent(matrix, phases, tolerance)
    if consistent and abs(offset) <= tolerance:
        return GridCheck(ALIGNED)
    if not consistent or near_ratio(profile, phases, tolerance) >= MAX_ONSET_AT_GRID:
        return GridCheck(ALIGNED if is_supported(matrix, phases, tolerance) else UNCLEAR)

    status = SHIFTED
    if any(abs(abs(offset) - musical) < MUSICAL_TOLERANCE for musical in MUSICAL_OFFSETS):
        bass = onset_matrix(values[:, 0], beat_times + BASS_DELAY_S, phases, beat_s).mean(axis=0)
        status = judge_musical_offset(bass, phases, offset, tolerance)
    if status != SHIFTED:
        return GridCheck(status)
    return fit_to_start(offset, beat_s, float(beat_times[0]))


def fit_to_start(offset: float, beat_s: float, first_beat_s: float) -> GridCheck:
    """Verschiebung in ms. Bei einem halben Beat ist die Richtung egal: nie vor den Songanfang schieben."""
    earliest_s = -MAX_CLAMP_MS / 1000
    if first_beat_s + offset * beat_s < earliest_s and abs(offset + HALF_BEAT) < MUSICAL_TOLERANCE:
        offset += 1
    shift_ms = round(offset * beat_s * 1000)
    return GridCheck(SHIFTED if first_beat_s + offset * beat_s >= earliest_s else TOO_EARLY, shift_ms)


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
    shifted = {path: shift_grid_bytes(path.read_bytes(), shift_ms) for path in paths}
    backup_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        shutil.copy2(path, backup_dir / path.name)
    try:
        for path, data in shifted.items():
            path.write_bytes(data)
    except OSError:
        restore_files(paths, backup_dir)
        raise


def restore_files(paths: list[Path], backup_dir: Path) -> None:
    for path in paths:
        shutil.copy2(backup_dir / path.name, path)


# ==========================================
# REKORDBOX LESEN
# ==========================================
def read_beat_times(dat: bytes) -> np.ndarray:
    """Zeiten aller Beats in Sekunden (PQTZ); ohne Beatgrid leer."""
    times = [struct.unpack_from(">I", dat, position)[0] for position in beat_time_positions(dat)]
    return np.array(times, dtype=np.float64) / 1000


def read_bands(ex2: bytes) -> np.ndarray:
    """Wellenform (PWV7) als Zeilen = Zeitpunkte, Spalten = Bass, Mitten, Höhen; ohne Wellenform leer."""
    for name, start in iter_tags(ex2):
        if name == b"PWV7":
            len_header, _, width, count = struct.unpack_from(">IIII", ex2, start + 4)
            return np.frombuffer(ex2, np.uint8, width * count, start + len_header).reshape(count, width)[:, :3]
    return np.zeros((0, 3))


def split_cues(cues: list, phrases, beat_times: np.ndarray) -> tuple[tuple, int]:
    """(unveränderte Gridline-Cues, Anzahl der selbst gesetzten)."""
    mood, entries = phrases or (0, [])
    points = {name: beat_ms(beat, beat_times) for name, beat in phrase_points(entries, mood).items()}
    known = {name: ms for name, ms in points.items() if ms is not None}
    movable = tuple(cue for cue in cues if is_untouched_auto_cue(cue, known))
    return movable, len(cues) - len(movable)


def plan_shift(db: MasterDatabase, content, check: GridCheck, beat_times: np.ndarray) -> GridPlan:
    """Was bei einem versetzten Song zu ändern ist. Liest nur."""
    dat, ext = db.read_anlz_file(content, "DAT"), db.read_anlz_file(content, "EXT")
    if anlz_cue_count([dat, ext]):
        return GridPlan(content, GridCheck(MARKED, check.shift_ms))
    paths = tuple(Path(db.get_anlz_path(content, kind)) for kind in ("DAT", "EXT"))
    for path in paths:  # schon jetzt prüfen, damit der Probelauf dasselbe meldet
        shift_grid_bytes(path.read_bytes(), check.shift_ms)
    cues, own_cues = split_cues(db.get_cue(ContentID=content.ID).all(), read_phrases(ext), beat_times)
    return GridPlan(content, check, paths, cues, own_cues)


def plan_song(db: MasterDatabase, content) -> GridPlan:
    """Prüft einen Song. Liest nur."""
    if not is_local_file(content) or not is_analysed(content):
        return GridPlan(content, GridCheck(NOT_ANALYSED))
    try:
        files = db.get_anlz_paths(content)
        if not files.get("DAT") or not files.get("EXT"):
            return GridPlan(content, GridCheck(NOT_ANALYSED))
        if not files.get("2EX"):
            return GridPlan(content, GridCheck(UNCLEAR))
        beat_times = read_beat_times(Path(files["DAT"]).read_bytes())
        check = measure_grid(read_bands(Path(files["2EX"]).read_bytes()), beat_times)
        return plan_shift(db, content, check, beat_times) if check.status == SHIFTED else GridPlan(content, check)
    except Exception as error:  # kaputte/unbekannte Analyse -> lieber nichts anfassen
        print(f"[!] {song_label(content)}: {error}")
        return GridPlan(content, GridCheck(UNREADABLE))


# ==========================================
# REKORDBOX SCHREIBEN
# ==========================================
def move_cue(cue, shift_ms: int, now: datetime) -> None:
    cue.InMsec = max(cue.InMsec + shift_ms, 0)
    cue.InFrame, cue.updated_at = to_frame(cue.InMsec), now


def apply_plan(db: MasterDatabase, plan: GridPlan, backup_dir: Path) -> None:
    """Verschiebt Grid und Gridline-Cues eines Songs – beides oder nichts."""
    paths, shift_ms = list(plan.paths), plan.check.shift_ms
    write_shifted_files(paths, shift_ms, backup_dir)
    if not plan.cues:
        return
    try:
        now = datetime.now()
        for cue in plan.cues:
            move_cue(cue, shift_ms, now)
        db.commit()
    except Exception:
        db.rollback()
        restore_files(paths, backup_dir)
        raise


# ==========================================
# AUSGABE
# ==========================================
def print_change(plan: GridPlan, dry_run: bool) -> None:
    moved = f", {len(plan.cues)} Gridline-Cues wandern mit" if plan.cues else ""
    kept = f", {plan.own_cues} eigene Cues bleiben – bitte prüfen" if plan.own_cues else ""
    print(f"[{'~' if dry_run else '✓'}] {song_label(plan.content)}: "
          f"Beatgrid um {plan.check.shift_ms:+d} ms verschoben{moved}{kept}")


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
    parser.add_argument("--nur-neu", action="store_true",
                        help=f"Nur Songs aus '{NEW_PLAYLIST_NAME}' (nicht auch alle aus '{PLAYLIST_NAME}')")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        songs = select_songs(db, find_folder(db, FOLDER_NAME), not args.nur_neu)
        print(f"{len(songs)} Songs werden geprüft.\n")
        plans = [plan_song(db, content) for content in songs]
        backup_root = GRID_BACKUP_DIR / f"{datetime.now():%Y%m%d-%H%M%S}"
        shifted = [plan for plan in plans if plan.check.status == SHIFTED]
        if not args.dry_run and any(plan.cues for plan in shifted):
            print(f"Backup: {backup_database(db)}\n")
        for plan in shifted:
            if not args.dry_run:
                apply_plan(db, plan, backup_root / str(plan.content.ID))
            print_change(plan, args.dry_run)
        print_summary(plans, args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    main()
