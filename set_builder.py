"""Set-Builder: schlägt Songs vor, die einer Energiekurve folgen – und speichert das Set in Rekordbox.

Kurven: opening (ruhig ➔ aufbauend), peak (hoch, mit Wellen), closing (hoch ➔ ausklingend),
full (ganzer Abend: Aufbau, Peak, Ausklang), flat (gleichbleibend).

Die Energie ist relativ zu den Songs, die zum Filter passen (1 = ruhigster, 10 = energiereichster
passender Song) – so hat auch ein reines Afro-House-Set eine echte Kurve. Bei der Auswahl zählen:
Abstand zur Zielenergie, harmonischer Übergang (Camelot) und sanfte Tempo-Wechsel.

Befehle (die App ruft sie auf):
    python set_builder.py vorschlag --anfrage anfrage.json        # liest nur, Ausgabe: eine JSON-Zeile
    python set_builder.py speichern --name "Club Opening" --songs ID ID … [--dry-run]
          -> legt die Wiedergabeliste "Tracks/Sets/<Name>" in dieser Reihenfolge an
"""
import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pyrekordbox import MasterDatabase
from pyrekordbox.utils import get_rekordbox_pid

from energy import load_energies
from genre_config import FOLDER_NAME, PLAYLIST_NAME, SETS_FOLDER_NAME
from profiles import ProfileError, Rules, rules_match
from sort_by_profile import song_facts
from sort_rekordbox_playlist import backup_database, ensure_folder, find_child, find_folder, load_songs

# Stützpunkte (Position 0–1, Energie 1–10), dazwischen linear
CURVES: dict[str, list[tuple[float, float]]] = {
    "opening": [(0.0, 2.0), (0.6, 4.0), (1.0, 5.5)],
    "peak": [(0.0, 7.0), (0.35, 9.0), (0.55, 8.0), (1.0, 9.5)],
    "closing": [(0.0, 8.0), (0.3, 7.5), (1.0, 4.0)],
    "full": [(0.0, 3.0), (0.35, 6.0), (0.7, 9.0), (0.85, 8.5), (1.0, 6.0)],
    "flat": [(0.0, 5.0), (1.0, 5.0)],
}
MIN_SLOTS, MAX_SLOTS = 2, 100
BEAM_WIDTH = 10
CANDIDATES_PER_STEP = 30
ALTERNATIVES = 5
# Gewichte der Kosten
ENERGY_WEIGHT = 2.0
BPM_FREE, BPM_SMALL, BPM_STEP_COST, BPM_JUMP_COST = 2, 6, 0.4, 0.8
KEY_PERFECT, KEY_BOOST, KEY_UNKNOWN, KEY_CLASH = 0.0, 1.0, 1.0, 2.5


@dataclass(frozen=True)
class Candidate:
    id: str
    energy: float          # relativ zum Filter, 1–10
    bpm: int = 0
    key: str = ""
    title: str = ""
    artist: str = ""
    length: int = 0
    absolute_energy: int = 0
    energy_source: str = ""


@dataclass(frozen=True)
class PlanRequest:
    curve: str
    slots: int
    locked: dict[int, str] = field(default_factory=dict)
    excluded: frozenset[str] = frozenset()


@dataclass(frozen=True)
class PlannedSlot:
    position: int
    target: float
    song: Candidate
    alternatives: tuple[Candidate, ...] = ()


# ==========================================
# BAUSTEINE
# ==========================================
def target_curve(curve: str, slots: int) -> list[float]:
    points = CURVES[curve]
    if slots == 1:
        return [points[0][1]]
    result = []
    for index in range(slots):
        x = index / (slots - 1)
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x0 <= x <= x1:
                result.append(round(y0 + (y1 - y0) * ((x - x0) / (x1 - x0) if x1 > x0 else 0), 2))
                break
    return result


def _camelot(key: str) -> tuple[int, str] | None:
    key = key.strip().upper()
    if len(key) < 2 or key[-1] not in "AB" or not key[:-1].isdigit():
        return None
    number = int(key[:-1])
    return (number, key[-1]) if 1 <= number <= 12 else None


def key_cost(previous: str, current: str) -> float:
    """0 = harmonisch (gleich, ±1, Dur/Moll-Wechsel), 1 = Energie-Sprung (±2), 2.5 = passt nicht."""
    a, b = _camelot(previous), _camelot(current)
    if a is None or b is None:
        return KEY_UNKNOWN
    distance = min((a[0] - b[0]) % 12, (b[0] - a[0]) % 12)
    if a[1] == b[1] and distance <= 1 or a[1] != b[1] and distance == 0:
        return KEY_PERFECT
    if a[1] == b[1] and distance == 2:
        return KEY_BOOST
    return KEY_CLASH


def bpm_cost(previous: int, current: int) -> float:
    if not previous or not current:
        return 0.5
    delta = abs(previous - current)
    if delta <= BPM_FREE:
        return 0.0
    if delta <= BPM_SMALL:
        return (delta - BPM_FREE) * BPM_STEP_COST
    return (BPM_SMALL - BPM_FREE) * BPM_STEP_COST + (delta - BPM_SMALL) * BPM_JUMP_COST


def transition_cost(previous: Candidate | None, current: Candidate) -> float:
    if previous is None:
        return 0.0
    return key_cost(previous.key, current.key) + bpm_cost(previous.bpm, current.bpm)


def step_cost(previous: Candidate | None, current: Candidate, target: float) -> float:
    return ENERGY_WEIGHT * abs(current.energy - target) + transition_cost(previous, current)


def relative_energies(scores: dict[str, float]) -> dict[str, float]:
    """Verteilt die Energie-Scores der passenden Songs über 1–10 (nach Rang)."""
    if not scores:
        return {}
    ordered = sorted(set(scores.values()))
    if len(ordered) == 1:
        return {song_id: 5.5 for song_id in scores}
    position = {value: index / (len(ordered) - 1) for index, value in enumerate(ordered)}
    return {song_id: round(1 + 9 * position[value], 2) for song_id, value in scores.items()}


def slot_count(minutes: int, minutes_per_track: float, pool_size: int) -> int:
    wanted = round(minutes / max(minutes_per_track, 1))
    return max(MIN_SLOTS, min(MAX_SLOTS, wanted, pool_size)) if pool_size >= MIN_SLOTS else pool_size


# ==========================================
# PLANUNG
# ==========================================
def plan_set(pool: list[Candidate], request: PlanRequest) -> list[PlannedSlot]:
    """Beam-Search über die Plätze: kleinste Summe aus Energie-Abstand und Übergangskosten."""
    by_id = {c.id: c for c in pool}
    available = sorted((c for c in pool if c.id not in request.excluded), key=lambda c: c.id)
    usable = {c.id for c in available} | {i for i in request.locked.values() if i in by_id}
    slots = min(max(request.slots, max(request.locked, default=-1) + 1), len(usable))
    if slots <= 0:
        return []
    targets = target_curve(request.curve, slots)
    locked_ids = set(request.locked.values())

    beams: list[tuple[float, tuple[Candidate, ...]]] = [(0.0, ())]
    for position, target in enumerate(targets):
        expanded = []
        for cost, chosen in beams:
            previous = chosen[-1] if chosen else None
            used = {c.id for c in chosen}
            if position in request.locked and request.locked[position] in by_id:
                options = [by_id[request.locked[position]]]
            else:
                options = [c for c in available if c.id not in used and c.id not in locked_ids]
                options = sorted(options, key=lambda c: (step_cost(previous, c, target), c.id))[:CANDIDATES_PER_STEP]
            expanded += [(cost + step_cost(previous, c, target), chosen + (c,)) for c in options]
        if not expanded:
            break
        beams = sorted(expanded, key=lambda b: (b[0], [c.id for c in b[1]]))[:BEAM_WIDTH]

    best = beams[0][1]
    return [PlannedSlot(i, targets[i], song, _alternatives(best, i, targets[i], available, request))
            for i, song in enumerate(best)]


def _alternatives(plan: tuple[Candidate, ...], index: int, target: float, available: list[Candidate],
                  request: PlanRequest) -> tuple[Candidate, ...]:
    """Beste Ersatz-Songs für einen Platz – passend zu Vorgänger und Nachfolger."""
    used = {c.id for c in plan} | set(request.locked.values())
    previous = plan[index - 1] if index > 0 else None
    following = plan[index + 1] if index + 1 < len(plan) else None

    def cost(c: Candidate) -> tuple[float, str]:
        after = transition_cost(c, following) if following else 0.0
        return step_cost(previous, c, target) + after, c.id

    return tuple(sorted((c for c in available if c.id not in used), key=cost)[:ALTERNATIVES])


# ==========================================
# REKORDBOX / AUSGABE
# ==========================================
def load_pool(db: MasterDatabase, rules: Rules, locked_ids: set[str]) -> tuple[list[Candidate], dict[str, Candidate]]:
    """(passende Songs, gesperrte Songs außerhalb des Filters) – beide mit derselben relativen Energie."""
    songs = load_songs(db, find_folder(db, FOLDER_NAME), PLAYLIST_NAME)
    energies = load_energies(db, songs)
    candidates = {}
    for content in songs:
        value = energies.get(str(content.ID))
        if value is None:
            continue
        facts = song_facts(content, value.energy)
        candidates[facts.id] = (facts, value, content)
    matching = {i: v for i, v in candidates.items() if rules_match(rules, v[0])}
    extra_ids = [i for i in sorted(locked_ids) if i in candidates and i not in matching]
    scored = {i: candidates[i][1].score for i in [*matching, *extra_ids]}
    relative = relative_energies(scored)

    def candidate(song_id: str, energy: float) -> Candidate:
        facts, value, content = candidates[song_id]
        return Candidate(id=song_id, energy=energy, bpm=facts.bpm, key=facts.key,
                         title=content.Title or content.FileNameL or "",
                         artist=content.Artist.Name if content.Artist else "",
                         length=int(content.Length or 0), absolute_energy=value.energy,
                         energy_source=value.source)

    return [candidate(i, relative[i]) for i in matching], [candidate(i, relative[i]) for i in extra_ids]


def song_json(c: Candidate) -> dict:
    return {"id": c.id, "title": c.title, "artist": c.artist, "bpm": c.bpm, "key": c.key, "length": c.length,
            "energy": c.energy, "absolute_energy": c.absolute_energy, "energy_source": c.energy_source}


def plan_json(plan: list[PlannedSlot], pool_size: int) -> dict:
    slots = []
    for slot in plan:
        previous = plan[slot.position - 1].song if slot.position else None
        slots.append({
            "position": slot.position,
            "target": slot.target,
            "song": song_json(slot.song),
            "key_cost": key_cost(previous.key, slot.song.key) if previous else 0.0,
            "bpm_delta": slot.song.bpm - previous.bpm if previous and previous.bpm and slot.song.bpm else 0,
            "alternatives": [song_json(c) for c in slot.alternatives],
        })
    return {"pool_size": pool_size, "slots": slots}


def run_plan(request_path: Path) -> None:
    try:
        data = json.loads(request_path.read_text(encoding="utf-8"))
        rules = Rules.from_dict(data.get("rules"))
        curve = data.get("curve", "full")
        if curve not in CURVES:
            raise ProfileError(f"Unbekannte Kurve '{curve}'")
    except (OSError, json.JSONDecodeError, ProfileError) as error:
        sys.exit(f"Fehler in der Anfrage: {error}")

    requested_locks = {int(pos): str(song_id) for pos, song_id in (data.get("locked") or {}).items()}
    db = MasterDatabase()
    try:
        # Gesperrte Songs dürfen auch außerhalb des Filters liegen
        pool, extra = load_pool(db, rules, set(requested_locks.values()))
    finally:
        db.close()
    known = {c.id for c in pool + extra}
    locked = {pos: song_id for pos, song_id in requested_locks.items() if song_id in known}
    slots = int(data.get("slots") or slot_count(int(data.get("minutes", 60)),
                                                float(data.get("minutes_per_track", 5)), len(pool)))
    request = PlanRequest(curve=curve, slots=min(slots, MAX_SLOTS), locked=locked,
                          excluded=frozenset(str(i) for i in data.get("excluded") or []))
    plan = plan_set(pool + extra, request)
    sys.stdout.write(json.dumps(plan_json(plan, len(pool)), ensure_ascii=False) + "\n")


def run_save(name: str, song_ids: list[str], dry_run: bool) -> None:
    name = " ".join(name.split())
    if not name:
        sys.exit("Fehler: Das Set braucht einen Namen.")
    if not dry_run and get_rekordbox_pid():
        sys.exit("Fehler: Rekordbox läuft. Bitte Rekordbox schließen und erneut starten (oder --dry-run nutzen).")
    db = MasterDatabase()
    try:
        tracks = find_folder(db, FOLDER_NAME)
        sets = find_child(db, tracks, SETS_FOLDER_NAME, is_folder=True)
        if find_child(db, sets, name, is_folder=False) is not None:
            sys.exit(f"Fehler: '{FOLDER_NAME}/{SETS_FOLDER_NAME}/{name}' gibt es schon – bitte anders nennen.")
        unique_ids = list(dict.fromkeys(song_ids))
        if len(unique_ids) < len(song_ids):
            print(f"[i] {len(song_ids) - len(unique_ids)} doppelte Songs werden nur einmal übernommen.")
        song_ids = unique_ids
        contents = [db.get_content(ID=i) for i in song_ids]
        missing = [i for i, c in zip(song_ids, contents) if c is None]
        if missing:
            sys.exit(f"Fehler: Songs nicht gefunden: {', '.join(missing)}")
        print(f"Set '{name}': {len(contents)} Songs ➔ '{FOLDER_NAME}/{SETS_FOLDER_NAME}/{name}'")
        for number, content in enumerate(contents, start=1):
            artist = content.Artist.Name if content.Artist else "?"
            print(f"  {number:2}. {artist} – {content.Title}")
        if dry_run:
            print("\nProbelauf – nichts wurde geändert.")
            return
        print(f"\nBackup: {backup_database(db)}")
        sets = ensure_folder(db, tracks, SETS_FOLDER_NAME, dry_run=False)
        playlist = db.create_playlist(name, parent=sets)
        for content in contents:
            db.add_to_playlist(playlist, content)
        db.commit()
        print(f"\nFertig! Set '{name}' mit {len(contents)} Songs angelegt.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Set-Builder: Sets nach Energiekurve vorschlagen und speichern.")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("vorschlag", help="Set vorschlagen (liest nur)")
    plan.add_argument("--anfrage", type=Path, required=True, help="JSON-Datei mit Kurve, Länge, Regeln, Sperren")
    save = commands.add_parser("speichern", help="Set als Wiedergabeliste in Tracks/Sets anlegen")
    save.add_argument("--name", required=True)
    save.add_argument("--songs", nargs="+", required=True, help="Song-IDs in Set-Reihenfolge")
    save.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts in Rekordbox ändern")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.command == "vorschlag":
        run_plan(args.anfrage)
    else:
        run_save(args.name, args.songs, args.dry_run)


if __name__ == "__main__":
    main()
