"""Setzt automatisch die wichtigsten Hot Cues (Intro, Drop, Break, Last Drop, Outro) – nur auf Wunsch.

Läuft automatisch als letzter Schritt von update_tracks.py (nur "Neu", mit --last-drop-ergaenzen).
Einzeln gestartet auch für bestehende Songs nutzbar (--bestehende).

Welche Songs?
    - ohne Option: nur die neuen Songs in "Tracks/Neu"
    - mit --bestehende: zusätzlich alle Songs in "Tracks/All" (bewusste Entscheidung nötig)

Welche Songs werden NIE verändert?
    Songs mit irgendeiner vorhandenen Markierung – Hot Cue, Memory Cue, Loop – egal ob in der
    Rekordbox-Datenbank oder in den Analysedateien. Ist das nicht sicher feststellbar, wird übersprungen.
    Außerdem: Streams, nicht analysierte Songs und Songs ohne Phrasenanalyse.
    Einzige Ausnahme, nur mit --last-drop-ergaenzen: Songs, deren Cues ALLE noch genau so sind, wie
    CratePrep sie gesetzt hat (Name, Slot, Standardfarbe, kein Loop, Position passt zur Phrasenanalyse),
    bekommen den fehlenden "Last Drop" auf dem ersten freien Slot dazu. Vorhandene Cues bleiben unberührt.

Woher kommen die Positionen?
    Aus der Rekordbox-Phrasenanalyse (Intro / Up / Down / Chorus / Outro bzw. Verse / Bridge / Chorus):
        Intro     = Beginn der ersten Phrase (heißt "Start", wenn die erste Phrase kein Intro ist)
        Drop      = Beginn des ersten Drops (Chorus)
        Break     = erster Breakdown nach dem Drop, sonst der letzte vor dem Drop
        Last Drop = Beginn des letzten Drops (entfällt, wenn es nur einen Drop gibt)
        Outro     = Beginn des Outros
    Die Cues liegen auf den Phrasengrenzen (Beatgrid) und werden chronologisch auf A–E gelegt,
    mit Namen und Standardfarbe. Weniger als 3 sichere Punkte -> der Song bleibt ohne Cues.
    Voraussetzung in Rekordbox: Einstellungen ➔ Analyse ➔ "Phrase" aktiviert, Songs analysiert.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.
Mehrfach ausführen ist ungefährlich: Songs mit Cues werden übersprungen bzw. nur einmal ergänzt.

Beispiele:
    python auto_hot_cues.py --dry-run
    python auto_hot_cues.py
    python auto_hot_cues.py --bestehende --dry-run
    python auto_hot_cues.py --bestehende --last-drop-ergaenzen --dry-run
"""
import argparse
import sys
from collections import Counter
from datetime import datetime
from uuid import uuid4

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb import models
from pyrekordbox.utils import get_rekordbox_pid

from check_analysis import is_analysed, is_local_file, song_label
from copy_cues_from_streams import HOT_CUE_LETTERS, to_frame
from genre_config import FOLDER_NAME, NEW_PLAYLIST_NAME, PLAYLIST_NAME
from sort_rekordbox_playlist import backup_database, find_child, find_folder, load_songs

# ==========================================
# KONFIGURATION
# ==========================================
HOT_CUE_SLOTS = (1, 2, 3, 5, 6)  # Rekordbox-Kind für A, B, C, D, E (4 wird von Rekordbox übersprungen)
MIN_CUES = 3                     # weniger sichere Punkte -> Song bleibt ohne Cues
NO_LOOP_END = -1                 # OutMsec ohne Loop
DEFAULT_COLOR = -1               # Rekordbox-Standardfarbe (wie deine vorhandenen Cues)
CUE_TAGS = ("PCOB", "PCO2")      # Cue-Listen in den Analysedateien
SAME_POSITION_MS = 5             # erlaubte Abweichung, damit ein Cue als "unverändert von CratePrep" gilt

LAST_DROP = "Last Drop"
LEGACY_DROP_2 = "Drop 2"         # Name aus der ersten Version (nur zum Wiedererkennen alter Cues)

# Phrasen-Arten je Stimmung (mood) der Rekordbox-Phrasenanalyse
HIGH_MOOD_ROLES = {1: "intro", 2: "build", 3: "break", 5: "drop", 6: "outro"}
MID_LOW_MOOD_ROLES = {1: "intro", **{kind: "verse" for kind in range(2, 8)}, 8: "break", 9: "drop", 10: "outro"}
PHRASE_ROLES = {1: HIGH_MOOD_ROLES, 2: MID_LOW_MOOD_ROLES, 3: MID_LOW_MOOD_ROLES}

# Gründe fürs Überspringen (für die Zusammenfassung)
SKIP_MARKED = "hat schon Markierungen"
SKIP_STREAM = "Stream / keine lokale Datei"
SKIP_UNANALYSED = "nicht analysiert"
SKIP_NO_PHRASES = "keine Phrasenanalyse"
SKIP_UNCLEAR = "zu wenig eindeutige Phrasen"
SKIP_UNREADABLE = "Analysedateien nicht lesbar"
SKIP_NO_LAST_DROP = "Last Drop schon da oder nur ein Drop"
SKIP_NO_SLOT = "kein Hot-Cue-Slot frei"


# ==========================================
# AUSWAHL DER CUE-POSITIONEN
# ==========================================
def phrase_role(mood: int, kind: int) -> str | None:
    """Bedeutung einer Phrase: intro, build, verse, break, drop, outro (unbekannt -> None)."""
    return PHRASE_ROLES.get(mood, {}).get(kind)


def block_starts(roles: list[tuple[int, str | None]], role: str) -> list[int]:
    """Beats, an denen ein zusammenhängender Block dieser Rolle beginnt."""
    starts, previous = [], None
    for beat, current in roles:
        if current == role and previous != role:
            starts.append(beat)
        previous = current
    return starts


def phrase_points(phrases: list[tuple[int, int]], mood: int) -> dict[str, int]:
    """Alle wichtigen Punkte {Name: Beat} in Prioritäts-Reihenfolge (inkl. 'Drop 2' zum Wiedererkennen)."""
    if not phrases:
        return {}
    roles = [(beat, phrase_role(mood, kind)) for beat, kind in phrases]
    drops, breaks = block_starts(roles, "drop"), block_starts(roles, "break")
    outros = block_starts(roles, "outro")

    first_beat, first_role = roles[0]
    points = {"Intro" if first_role == "intro" else "Start": first_beat}
    if drops:
        drop = drops[0]
        points["Drop"] = drop
        after = [beat for beat in breaks if beat > drop]
        before = [beat for beat in breaks if first_beat < beat < drop]
        if after or before:
            points["Break"] = after[0] if after else before[-1]
        if len(drops) > 1:
            points[LAST_DROP] = drops[-1]
            points[LEGACY_DROP_2] = drops[1]
    if outros:
        points["Outro"] = outros[0]
    return points


def choose_cues(phrases: list[tuple[int, int]], mood: int) -> list[tuple[str, int]]:
    """[(Name, Beat)] chronologisch, 3–5 Einträge – oder [] wenn nicht eindeutig genug."""
    points = [(name, beat) for name, beat in phrase_points(phrases, mood).items() if name != LEGACY_DROP_2]
    unique = list({beat: (name, beat) for name, beat in reversed(points)}.values())
    ordered = sorted(unique, key=lambda cue: cue[1])[:len(HOT_CUE_SLOTS)]
    return ordered if len(ordered) >= MIN_CUES else []


def is_untouched_auto_cue(cue, points_ms: dict[str, int]) -> bool:
    """True, wenn der Cue genau so ist, wie CratePrep ihn gesetzt hätte (nichts selbst geändert)."""
    expected = points_ms.get(cue.Comment)
    return (
        cue.Kind in HOT_CUE_SLOTS
        and expected is not None
        and abs((cue.InMsec or 0) - expected) <= SAME_POSITION_MS
        and (cue.OutMsec is None or cue.OutMsec < 0)
        and cue.Color == DEFAULT_COLOR
    )


def plan_last_drop(cues: list, points_ms: dict[str, int]) -> tuple[tuple[int, int] | None, str | None]:
    """((Slot, Position in ms), None) für einen fehlenden Last Drop – oder (None, Grund)."""
    if not all(is_untouched_auto_cue(cue, points_ms) for cue in cues):
        return None, SKIP_MARKED
    last_drop = points_ms.get(LAST_DROP)
    if last_drop is None or any(abs((cue.InMsec or 0) - last_drop) <= SAME_POSITION_MS for cue in cues):
        return None, SKIP_NO_LAST_DROP
    used = {cue.Kind for cue in cues}
    free = [slot for slot in HOT_CUE_SLOTS if slot not in used]
    if not free:
        return None, SKIP_NO_SLOT
    return (free[0], last_drop), None


def beat_ms(beat: int, beat_times: list[float]) -> int | None:
    """Position eines Beats (1 = erster Beat) in ms; außerhalb des Beatgrids -> None."""
    if not 1 <= beat <= len(beat_times):
        return None
    return round(float(beat_times[beat - 1]) * 1000)


def anlz_cue_count(anlz_files: list) -> int:
    """Anzahl der Cues (Hot Cues, Memory Cues, Loops), die in den Analysedateien stehen."""
    return sum(tag.struct.content.count for anlz in anlz_files for tag in anlz.tags if tag.type in CUE_TAGS)


# ==========================================
# REKORDBOX LESEN
# ==========================================
def read_analysis(db: MasterDatabase, content):
    """(DAT, EXT) der Rekordbox-Analyse; fehlt etwas -> None."""
    dat, ext = db.read_anlz_file(content, "DAT"), db.read_anlz_file(content, "EXT")
    return (dat, ext) if dat is not None and ext is not None else None


def read_phrases(ext) -> tuple[int, list[tuple[int, int]]] | None:
    """(mood, [(Beat, Phrasen-Art)]) aus der Phrasenanalyse (PSSI), sonst None."""
    if "PSSI" not in [tag.type for tag in ext.tags]:
        return None
    pssi = ext.get_tag("PSSI").struct.content
    return int(pssi.mood), sorted((int(e.beat), int(e.kind)) for e in pssi.entries)


def read_song(db: MasterDatabase, content):
    """(Cue-Anzahl in den Analysedateien, Phrasen oder None, Beat-Zeiten) – None ohne Analyse."""
    analysis = read_analysis(db, content)
    if analysis is None:
        return None
    dat, ext = analysis
    _, _, beat_times = dat.get("beat_grid")
    return anlz_cue_count([dat, ext]), read_phrases(ext), beat_times


def plan_fresh(phrases, beat_times) -> tuple[list[tuple[int, str, int]], str | None]:
    """Cues für einen Song ganz ohne Markierungen: [(Slot, Name, ms)] oder ([], Grund)."""
    if phrases is None:
        return [], SKIP_NO_PHRASES
    mood, entries = phrases
    positions = [(name, beat_ms(beat, beat_times)) for name, beat in choose_cues(entries, mood)]
    if not positions or any(ms is None for _, ms in positions):
        return [], SKIP_UNCLEAR
    return [(slot, name, ms) for slot, (name, ms) in zip(HOT_CUE_SLOTS, positions)], None


def plan_extension(cues: list, anlz_cues: int, phrases, beat_times) -> tuple[list[tuple[int, str, int]], str | None]:
    """Last Drop für Songs mit unveränderten CratePrep-Cues: [(Slot, Name, ms)] oder ([], Grund)."""
    if phrases is None or anlz_cues not in (0, len(cues)):
        return [], SKIP_MARKED
    mood, entries = phrases
    points_ms = {name: beat_ms(beat, beat_times) for name, beat in phrase_points(entries, mood).items()}
    planned, reason = plan_last_drop(cues, {n: ms for n, ms in points_ms.items() if ms is not None})
    if planned is None:
        return [], reason
    slot, in_ms = planned
    return [(slot, LAST_DROP, in_ms)], None


def plan_song(db: MasterDatabase, content, add_last_drop: bool) -> tuple[list[tuple[int, str, int]], str | None]:
    """([(Slot, Name, Position in ms)], None) oder ([], Grund fürs Überspringen). Liest nur."""
    if not is_local_file(content):
        return [], SKIP_STREAM
    cues = db.get_cue(ContentID=content.ID).all()
    if cues and not add_last_drop:
        return [], SKIP_MARKED
    if not is_analysed(content):
        return [], SKIP_UNANALYSED if not cues else SKIP_MARKED
    try:
        song = read_song(db, content)
    except Exception as error:  # kaputte/unbekannte Analyse -> lieber nichts anfassen
        print(f"[!] {song_label(content)}: {SKIP_UNREADABLE} ({error})")
        return [], SKIP_UNREADABLE
    if song is None:
        return [], SKIP_UNANALYSED if not cues else SKIP_MARKED
    anlz_cues, phrases, beat_times = song
    if cues:
        return plan_extension(cues, anlz_cues, phrases, beat_times)
    if anlz_cues > 0:
        return [], SKIP_MARKED
    return plan_fresh(phrases, beat_times)


def select_songs(db: MasterDatabase, tracks, include_existing: bool) -> list:
    """Neue Songs aus 'Neu'; mit include_existing zusätzlich alle aus 'All' (ohne Duplikate)."""
    songs = []
    if find_child(db, tracks, NEW_PLAYLIST_NAME, is_folder=False) is not None:
        songs += load_songs(db, tracks, NEW_PLAYLIST_NAME)
    if include_existing:
        songs += load_songs(db, tracks, PLAYLIST_NAME)
    return list({c.ID: c for c in songs}.values())


# ==========================================
# REKORDBOX SCHREIBEN
# ==========================================
def new_hot_cue(db: MasterDatabase, content, slot: int, name: str, in_ms: int, now: datetime):
    return models.DjmdCue.create(
        ID=str(db.generate_unused_id(models.DjmdCue, is_28_bit=False)),
        ContentID=str(content.ID),
        ContentUUID=content.UUID,
        UUID=str(uuid4()),
        InMsec=in_ms, InFrame=to_frame(in_ms), InMpegFrame=0, InMpegAbs=0,
        OutMsec=NO_LOOP_END, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0,
        Kind=slot, Color=DEFAULT_COLOR, Comment=name,
        created_at=now, updated_at=now,
    )


def apply_song(db: MasterDatabase, content, planned: list[tuple[int, str, int]], dry_run: bool) -> None:
    cue_list = ", ".join(f"{HOT_CUE_LETTERS[slot]} {name} {ms / 1000:.1f}s" for slot, name, ms in planned)
    print(f"[{'~' if dry_run else '✓'}] {song_label(content)}: {cue_list}")
    if dry_run:
        return
    now = datetime.now()
    for slot, name, in_ms in planned:
        db.add(new_hot_cue(db, content, slot, name, in_ms, now))


def print_summary(done: int, skipped: Counter, dry_run: bool) -> None:
    print()
    for reason, count in skipped.most_common():
        print(f"[–] {count} Songs übersprungen: {reason}")
    if skipped[SKIP_NO_PHRASES] or skipped[SKIP_UNANALYSED]:
        print("    Tipp: In Rekordbox analysieren (Einstellungen ➔ Analyse ➔ 'Phrase' aktivieren).")
    if dry_run:
        print(f"\nProbelauf – würde bei {done} Songs Hot Cues setzen. Nichts wurde geändert.")
    else:
        print(f"\nFertig! Bei {done} Songs Hot Cues gesetzt.")


# ==========================================
# START
# ==========================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Optional: 3–5 Hot Cues aus der Phrasenanalyse setzen.")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    parser.add_argument("--bestehende", action="store_true",
                        help=f"Auch bestehende Songs aus '{PLAYLIST_NAME}' (nicht nur '{NEW_PLAYLIST_NAME}')")
    parser.add_argument("--last-drop-ergaenzen", action="store_true",
                        help="Songs mit unveränderten CratePrep-Cues bekommen den fehlenden 'Last Drop' dazu")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        tracks = find_folder(db, FOLDER_NAME)
        songs = select_songs(db, tracks, args.bestehende)
        scope = f"'{NEW_PLAYLIST_NAME}' + '{PLAYLIST_NAME}'" if args.bestehende else f"'{NEW_PLAYLIST_NAME}'"
        print(f"{len(songs)} Songs in {scope} geprüft. Songs mit eigenen Markierungen bleiben unverändert.\n")

        plans = [(content, *plan_song(db, content, args.last_drop_ergaenzen)) for content in songs]
        todo = [(content, planned) for content, planned, reason in plans if reason is None]
        skipped = Counter(reason for _, _, reason in plans if reason is not None)

        if todo and not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")
        for content, planned in todo:
            apply_song(db, content, planned, args.dry_run)
        if todo and not args.dry_run:
            db.commit()
        print_summary(len(todo), skipped, args.dry_run)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
