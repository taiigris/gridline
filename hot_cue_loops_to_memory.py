"""Macht aus Hot-Cue-Loops Memory-Loops mit "Active Loop" – damit der CDJ von selbst in den Loop läuft.

Auf CDJs / XDJs startet ein Loop beim Durchspielen nur automatisch, wenn er ein Memory-Loop mit
"Active Loop" ist. Liegt der Loop auf einem Hot Cue, läuft der Song einfach durch.

Was passiert (alle Songs der Sammlung):
    - jeder Hot Cue mit Loop wird zu einem Memory-Loop – gleiche Position, Länge, Name und Farbe.
      Der Hot-Cue-Slot wird dadurch frei.
    - pro Song bekommt genau EIN Loop "Active Loop" (mehr erlaubt Rekordbox nicht):
        1. hat der Song schon einen aktiven Memory-Loop, bleibt es dabei
        2. sonst der Hot-Cue-Loop, den du in Rekordbox schon als "Active Loop" markiert hattest
        3. sonst der früheste Loop im Song
    - gibt es denselben Loop schon als Memory-Loop, wird er nicht doppelt angelegt – der Hot Cue entfällt.
Hot Cues ohne Loop, Memory Cues und vorhandene Memory-Loops bleiben unverändert.

Songs, die du ausnimmst (--auslassen, in der App per Häkchen), bleiben komplett unverändert.

Rekordbox muss zum Schreiben geschlossen sein. Vorher wird master.db gesichert.
Mehrfach ausführen ist ungefährlich: Danach gibt es keine Hot-Cue-Loops mehr, die umgewandelt werden müssten.

Beispiele:
    python hot_cue_loops_to_memory.py --dry-run
    python hot_cue_loops_to_memory.py
    python hot_cue_loops_to_memory.py --auslassen 123456 789012
    python hot_cue_loops_to_memory.py --liste       # betroffene Songs als JSON (für die App)
"""
import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from check_analysis import song_label
from copy_cues_from_streams import HOT_CUE_LETTERS, has_loop
from sort_rekordbox_playlist import backup_database

# ==========================================
# KONFIGURATION
# ==========================================
MEMORY_CUE_KIND = 0      # Rekordbox-Kind für Memory Cues (1–9 = Hot Cues)
SAME_POSITION_MS = 5     # Loop-Anfang und -Ende so nah beieinander -> derselbe Loop
ACTIVE, INACTIVE = 1, 0  # Werte für DjmdCue.ActiveLoop


# ==========================================
# PLANUNG (liest nur)
# ==========================================
@dataclass(frozen=True)
class LoopChange:
    cue: object               # der Hot-Cue-Loop
    duplicate: object | None  # vorhandener Memory-Loop an derselben Stelle -> Hot Cue entfällt
    activate: bool            # dieser Loop wird der "Active Loop" des Songs


def is_hot_cue_loop(cue) -> bool:
    return cue.Kind != MEMORY_CUE_KIND and has_loop(cue)


def is_memory_loop(cue) -> bool:
    return cue.Kind == MEMORY_CUE_KIND and has_loop(cue)


def same_loop(a, b) -> bool:
    return abs(a.InMsec - b.InMsec) <= SAME_POSITION_MS and abs(a.OutMsec - b.OutMsec) <= SAME_POSITION_MS


def choose_active(hot_loops: list):
    """Vorher als Active Loop markierter Hot-Cue-Loop, sonst der früheste."""
    marked = [cue for cue in hot_loops if cue.ActiveLoop]
    return min(marked or hot_loops, key=lambda cue: cue.InMsec)


def plan_song(cues: list) -> list[LoopChange]:
    """Änderungen für die Hot-Cue-Loops eines Songs, chronologisch. Verändert die Cues nicht."""
    hot_loops = sorted((cue for cue in cues if is_hot_cue_loop(cue)), key=lambda cue: (cue.InMsec, cue.Kind))
    if not hot_loops:
        return []
    memory_loops = [cue for cue in cues if is_memory_loop(cue)]
    active = None if any(cue.ActiveLoop for cue in memory_loops) else choose_active(hot_loops)

    changes, targets = [], memory_loops
    for cue in hot_loops:
        duplicate = next((target for target in targets if same_loop(cue, target)), None)
        changes.append(LoopChange(cue, duplicate, cue is active))
        if duplicate is None:
            targets = [*targets, cue]
    return changes


def describe_change(change: LoopChange) -> str:
    cue = change.cue
    name = f" „{cue.Comment}“" if cue.Comment else ""
    where = f"Hot Cue {HOT_CUE_LETTERS.get(cue.Kind, cue.Kind)}{name} {cue.InMsec / 1000:.1f}–{cue.OutMsec / 1000:.1f} s"
    result = "Memory-Loop gibt es schon, Hot Cue entfällt" if change.duplicate is not None else "Memory-Loop"
    return f"{where} ➔ {result}{' (Active Loop)' if change.activate else ''}"


def without_songs(plans: dict, skipped: set[str]) -> dict:
    """Pläne ohne die ausgenommenen Songs (neues dict)."""
    return {song_id: changes for song_id, changes in plans.items() if str(song_id) not in skipped}


def song_entry(song_id, song_label_text: str, changes: list[LoopChange]) -> dict:
    """Ein Song für die Auswahlliste der App."""
    return {"id": str(song_id), "label": song_label_text, "loops": [describe_change(c) for c in changes]}


# ==========================================
# REKORDBOX
# ==========================================
def songs_with_hot_cue_loops(db: MasterDatabase) -> dict[str, list]:
    """{ContentID: [alle Cues des Songs]} für alle Songs mit mindestens einem Hot-Cue-Loop."""
    by_song = defaultdict(list)
    for cue in db.get_cue().all():
        by_song[cue.ContentID].append(cue)
    return {song_id: cues for song_id, cues in by_song.items() if any(is_hot_cue_loop(c) for c in cues)}


def apply_change(db: MasterDatabase, change: LoopChange, now: datetime) -> None:
    if change.duplicate is not None:
        if change.activate:
            change.duplicate.ActiveLoop, change.duplicate.updated_at = ACTIVE, now
        db.delete(change.cue)
        return
    cue = change.cue
    cue.Kind, cue.ActiveLoop, cue.updated_at = MEMORY_CUE_KIND, ACTIVE if change.activate else INACTIVE, now


def label(db: MasterDatabase, song_id: str) -> str:
    content = db.get_content(ID=song_id)
    return song_label(content) if content is not None else f"Song {song_id}"


# ==========================================
# START
# ==========================================
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Hot-Cue-Loops in Memory-Loops mit 'Active Loop' umwandeln (laufen auf CDJs automatisch an).")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    parser.add_argument("--auslassen", nargs="+", default=[], metavar="SONG_ID",
                        help="Diese Songs (Rekordbox-ID) nicht umwandeln")
    parser.add_argument("--liste", action="store_true",
                        help="Nur die betroffenen Songs als JSON ausgeben (liest nur, für die App)")
    return parser.parse_args()


def print_song_list(db: MasterDatabase, plans: dict) -> None:
    entries = [song_entry(song_id, label(db, song_id), changes) for song_id, changes in plans.items()]
    entries.sort(key=lambda entry: entry["label"].lower())
    print(json.dumps(entries, ensure_ascii=False))


def main() -> None:
    args = parse_args()
    if not args.dry_run and not args.liste and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")

    db = MasterDatabase()
    try:
        all_plans = {song_id: plan_song(cues) for song_id, cues in songs_with_hot_cue_loops(db).items()}
        if args.liste:
            print_song_list(db, all_plans)
            return
        plans = without_songs(all_plans, set(args.auslassen))
        print(f"{len(all_plans)} Songs mit Loops auf Hot Cues gefunden.")
        if skipped := len(all_plans) - len(plans):
            print(f"{skipped} davon ausgenommen – bleiben unverändert.")
        print()
        if plans and not args.dry_run:
            print(f"Backup: {backup_database(db)}\n")

        now = datetime.now()
        for song_id, changes in sorted(plans.items(), key=lambda item: label(db, item[0]).lower()):
            print(f"[{'~' if args.dry_run else '✓'}] {label(db, song_id)}")
            for change in changes:
                print(f"      {describe_change(change)}")
                if not args.dry_run:
                    apply_change(db, change, now)

        loops = sum(len(changes) for changes in plans.values())
        if args.dry_run:
            print(f"\nProbelauf – würde {loops} Hot-Cue-Loops in {len(plans)} Songs zu Memory-Loops machen. "
                  "Nichts wurde geändert.")
            return
        if plans:
            db.commit()
        print(f"\nFertig! {loops} Hot-Cue-Loops in {len(plans)} Songs sind jetzt Memory-Loops.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
