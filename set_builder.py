"""Set-Builder: schlägt Songs vor, die einer Energiekurve folgen – und speichert das Set in Rekordbox.

Kurven: opening (ruhig ➔ aufbauend), peak (hoch, mit Wellen), closing (hoch ➔ ausklingend),
full (ganzer Abend: Aufbau, Peak, Ausklang), flat (gleichbleibend).

Die Energie ist relativ zu den Songs, die zum Filter passen (1 = ruhigster, 10 = energiereichster
passender Song) – so hat auch ein reines Afro-House-Set eine echte Kurve. Bei der Auswahl zählen:
Abstand zur Zielenergie, harmonischer Übergang (Camelot) und sanfte Tempo-Wechsel.

Zum Vorhören und Mixen bekommt jeder Song seinen Dateipfad, das exakte Tempo und Zeitpunkte aus den
Hot Cues (Drop, Last Drop, Intro, Outro). Mit Beatgrid liegen alle Zeitpunkte auf Taktanfängen, damit
die App zwei Songs taktgenau übereinanderlegen kann.

Befehle (die App ruft sie auf):
    python set_builder.py vorschlag --anfrage anfrage.json        # liest nur, Ausgabe: eine JSON-Zeile
    python set_builder.py speichern --name "Club Opening" --songs ID ID … [--dry-run]
          -> legt die Wiedergabeliste "Tracks/Sets/<Name>" in dieser Reihenfolge an
"""
import argparse
import bisect
import json
import random
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple

from pyrekordbox import MasterDatabase
from pyrekordbox.masterdb import models
from pyrekordbox.utils import get_rekordbox_pid

from auto_hot_cues import HOT_CUE_SLOTS, LAST_DROP
from check_analysis import is_local_file
from energy import load_energies
from genre_config import FOLDER_NAME, PLAYLIST_NAME, SETS_FOLDER_NAME
from profiles import ProfileError, Rules, rules_match
from song_style import is_edit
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
MIN_MINUTES_PER_TRACK = 1.0
BEAM_WIDTH = 10
CANDIDATES_PER_STEP = 30
# Ersatz-Songs pro Platz: die App zeigt immer 5, die nicht (mehr) im Set sind – der Rest ist Reserve,
# falls Songs aus der Liste inzwischen eingesetzt oder entfernt wurden
ALTERNATIVE_RESERVE = 20
ALTERNATIVE_GENRE_COST = 0.75       # anderes Genre als der ersetzte Song
# Gewichte der Kosten (DJ-Faustregeln, siehe flow_cost)
ENERGY_WEIGHT = 2.0
BPM_FREE, BPM_SMALL, BPM_STEP_COST, BPM_JUMP_COST = 2, 6, 0.4, 0.8
BPM_AGAINST_CURVE_COST = 0.3        # je BPM, wenn das Tempo gegen die Kurve läuft (fällt im Aufbau)
KEY_PERFECT, KEY_BOOST, KEY_DIAGONAL, KEY_UNKNOWN, KEY_CLASH = 0.0, 1.0, 1.2, 1.0, 2.5
ENERGY_JUMP_FREE, ENERGY_JUMP_COST = 1.0, 1.5   # Nachbarn sollen nicht mehr als einen Schritt springen
GENRE_RUN_FREE, GENRE_RUN_COST = 2, 1.5         # ab dem dritten gleichen Genre in Folge kostet es
ARTIST_REPEAT_COST, ARTIST_WINDOW, ARTIST_NEARBY_COST = 3.0, 4, 1.0
# Edits (Mashups, Bootlegs, Pop-Remixe – song_style.is_edit) sind Würze: leicht benachteiligt und
# höchstens jeder dritte Song
EDIT_COST, EDIT_SPACING, EDIT_NEARBY_COST = 0.5, 3, 2.5
# Abwechslung: jeder Vorschlag würfelt pro Song einen kleinen Aufschlag (in Kosten-Einheiten).
# 1,5 entspricht 0,75 Energie-Stufen – genug für neue Sets, zu wenig, um die Kurve zu verlassen.
VARIETY = 1.5
# Vorhören: Hot-Cue-Namen (von auto_hot_cues) in dieser Reihenfolge, sonst Anteile der Songlänge
PREVIEW_CUES = ("Drop", LAST_DROP)
MIX_OUT_CUE = "Outro"
BREAK_CUE = "Break"
MIX_IN_CUES = ("Intro", "Start")
PREVIEW_SKIP_SHARE = 0.1        # Cues im ersten Zehntel (Intro) zählen nicht als Vorhör-Start
PREVIEW_FALLBACK_SHARE = 1 / 3
MIX_OUT_BEFORE_END_MS = 30_000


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
    path: str = ""          # leer bei Streams
    preview_ms: int = 0
    mix_in_ms: int = 0
    mix_out_ms: int = 0
    bpm_exact: float = 0.0          # aus dem Beatgrid bzw. Rekordbox (zwei Nachkommastellen)
    drop_ms: int | None = None
    last_drop_ms: int | None = None
    break_ms: int | None = None     # Breakdown (für den Übergang „Breakdown-Blend“)
    on_grid: bool = False           # Zeitpunkte liegen auf Taktanfängen
    genre: str = ""                 # Hauptgenre (genre_config.GENRE_GROUPS)
    is_edit: bool = False           # Mashup, Bootleg, Edit-Pack, inoffizieller Remix (song_style.is_edit)


@dataclass(frozen=True)
class PlanRequest:
    curve: str
    slots: int
    locked: dict[int, str] = field(default_factory=dict)
    excluded: frozenset[str] = frozenset()
    # None = ohne Zufall (reproduzierbar); sonst neuer Vorschlag pro Seed
    seed: int | None = None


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
    """Harmonisches Mixen nach dem Camelot-Rad:
    0 = harmonisch (gleich, ±1, Dur/Moll-Wechsel), 1 = Energie-Boost (±2 oder +7 = ein Halbton hoch),
    1,2 = diagonal (8A ➔ 9B / 9B ➔ 8A), 2,5 = passt nicht."""
    a, b = _camelot(previous), _camelot(current)
    if a is None or b is None:
        return KEY_UNKNOWN
    forward = (b[0] - a[0]) % 12
    distance = min(forward, 12 - forward)
    same_mode = a[1] == b[1]
    if same_mode and distance <= 1 or not same_mode and distance == 0:
        return KEY_PERFECT
    if same_mode and (distance == 2 or forward == 7):
        return KEY_BOOST
    if not same_mode and (a[1] == "A" and forward == 1 or a[1] == "B" and forward == 11):
        return KEY_DIAGONAL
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


def _artists(song: Candidate) -> set[str]:
    """Einzelne Künstler (\"A, B & C feat. D\" ➔ {a, b, c, d})."""
    text = song.artist.lower()
    for separator in (" feat. ", " ft. ", " featuring ", " & ", " x ", " vs ", ";", "/"):
        text = text.replace(separator, ",")
    return {name.strip() for name in text.split(",") if name.strip()}


def flow_cost(history: tuple[Candidate, ...], current: Candidate, target: float, previous_target: float | None) -> float:
    """Was einen Übergang im Set gut klingen lässt – über die Tonart hinaus:
    - Energie: Nachbarn springen höchstens etwa eine Stufe (sonst „Loch“ oder „Schlag“ auf der Tanzfläche)
    - Tempo folgt der Kurve: im Aufbau nicht langsamer werden, im Ausklang nicht schneller
    - Genres durchmischen: höchstens zwei gleiche hintereinander ohne Aufpreis
    - Künstler nicht direkt wiederholen und nicht zu dicht beieinander
    - Edits (Pop-/80er-Songs als Club-Remix, Mashups) nur als Würze, mit Abstand zueinander"""
    if not history:
        return 0.0
    previous = history[-1]
    cost = transition_cost(previous, current)
    jump = abs(current.energy - previous.energy)
    cost += max(jump - ENERGY_JUMP_FREE, 0) * ENERGY_JUMP_COST
    if previous_target is not None and previous.bpm and current.bpm:
        rising = target - previous_target
        tempo = current.bpm - previous.bpm
        if rising * tempo < 0:
            cost += max(abs(tempo) - BPM_FREE, 0) * BPM_AGAINST_CURVE_COST
    if current.genre:
        run = 0
        for song in reversed(history):
            if song.genre != current.genre:
                break
            run += 1
        cost += max(run + 1 - GENRE_RUN_FREE, 0) * GENRE_RUN_COST
    if current.is_edit and any(song.is_edit for song in history[-(EDIT_SPACING - 1):]):
        cost += EDIT_NEARBY_COST
    artists = _artists(current)
    if artists:
        if artists & _artists(previous):
            cost += ARTIST_REPEAT_COST
        elif any(artists & _artists(song) for song in history[-ARTIST_WINDOW:-1]):
            cost += ARTIST_NEARBY_COST
    return cost


def step_cost(history: tuple[Candidate, ...], current: Candidate, target: float,
              previous_target: float | None = None, noise: float = 0.0) -> float:
    edit = EDIT_COST if current.is_edit else 0.0
    return (ENERGY_WEIGHT * abs(current.energy - target) + flow_cost(history, current, target, previous_target)
            + edit + noise)


class PreviewPoints(NamedTuple):
    preview_ms: int
    mix_in_ms: int
    mix_out_ms: int


def preview_points(cues: list[tuple[str, int]], length_s: int) -> PreviewPoints:
    """Vorhören, Einmischen und Ausmischen (ms) – aus den Hot Cues (Name, Position in ms), sonst aus der Länge."""
    length_ms = max(length_s, 0) * 1000
    inside = [(name, ms) for name, ms in cues if ms >= 0 and (not length_ms or ms < length_ms)]
    named = {name: ms for name, ms in sorted(inside, key=lambda cue: cue[1], reverse=True)}
    after_intro = sorted(ms for _, ms in inside if ms >= length_ms * PREVIEW_SKIP_SHARE and ms > 0)
    preview = next((named[name] for name in PREVIEW_CUES if name in named), None)
    if preview is None:
        preview = after_intro[0] if after_intro else int(length_ms * PREVIEW_FALLBACK_SHARE)
    mix_in = next((named[name] for name in MIX_IN_CUES if name in named), 0)
    mix_out = named.get(MIX_OUT_CUE, max(length_ms - MIX_OUT_BEFORE_END_MS, 0))
    return PreviewPoints(preview, mix_in, mix_out)


def drop_points(cues: list[tuple[str, int]]) -> tuple[int | None, int | None]:
    """(erster Drop, letzter Drop) in ms aus den Hot Cues – fehlt einer, gilt der andere."""
    named: dict[str, int] = {}
    for name, ms in sorted(cues, key=lambda cue: cue[1], reverse=True):
        named[name] = ms
    drop, last_drop = named.get("Drop"), named.get(LAST_DROP)
    return (drop if drop is not None else last_drop), (last_drop if last_drop is not None else drop)


def break_point(cues: list[tuple[str, int]]) -> int | None:
    """Breakdown in ms aus dem Hot Cue „Break“ (frühester, falls mehrere)."""
    return min((ms for name, ms in cues if name == BREAK_CUE), default=None)


@dataclass(frozen=True)
class BeatGrid:
    downbeats_ms: tuple[int, ...]   # Taktanfänge (Schlag 1)
    bpm: float


def snap_to_downbeat(ms: int, grid: BeatGrid) -> int:
    """Nächster Taktanfang."""
    downbeats = grid.downbeats_ms
    index = bisect.bisect_left(downbeats, ms)
    neighbours = downbeats[max(index - 1, 0):index + 1]
    return min(neighbours, key=lambda beat: (abs(beat - ms), beat))


def on_beat_grid(song: Candidate, grid: BeatGrid | None) -> Candidate:
    """Legt alle Zeitpunkte auf Taktanfänge und übernimmt das exakte Tempo – ohne Beatgrid unverändert.
    Liegt ein Zeitpunkt mehr als einen Takt neben jedem Taktanfang (Beatgrid deckt den Song nicht ab),
    bleibt er, wo er ist, und der Song gilt als nicht taktgenau."""
    if grid is None or not grid.downbeats_ms:
        return song
    tempo = grid.bpm or song.bpm_exact or song.bpm
    # Ein Takt in ms: im Raster liegt jeder Punkt höchstens einen halben Takt daneben, nur an den Rändern mehr
    # (z. B. Intro einen Schlag vor dem ersten Taktanfang)
    max_distance = 240_000 / tempo if tempo else 0
    is_on_grid = True

    def snap(ms: int | None) -> int | None:
        nonlocal is_on_grid
        if ms is None:
            return None
        snapped = snap_to_downbeat(ms, grid)
        if abs(snapped - ms) > max_distance:
            is_on_grid = False
            return ms
        return snapped

    aligned = replace(song, preview_ms=snap(song.preview_ms), mix_in_ms=snap(song.mix_in_ms),
                      mix_out_ms=snap(song.mix_out_ms), drop_ms=snap(song.drop_ms),
                      last_drop_ms=snap(song.last_drop_ms), break_ms=snap(song.break_ms), bpm_exact=round(grid.bpm, 3) or song.bpm_exact)
    return replace(aligned, on_grid=is_on_grid)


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
    wanted = round(minutes / max(minutes_per_track, MIN_MINUTES_PER_TRACK))
    return max(MIN_SLOTS, min(MAX_SLOTS, wanted, pool_size)) if pool_size >= MIN_SLOTS else pool_size


# ==========================================
# PLANUNG
# ==========================================
def variety_noise(songs: list[Candidate], seed: int | None) -> dict[str, float]:
    """Pro Song ein zufälliger Aufschlag 0–VARIETY – gleicher Seed, gleiche Werte; ohne Seed keiner."""
    if seed is None:
        return {}
    rng = random.Random(seed)
    return {c.id: rng.uniform(0, VARIETY) for c in sorted(songs, key=lambda c: c.id)}


def plan_set(pool: list[Candidate], request: PlanRequest) -> list[PlannedSlot]:
    """Beam-Search über die Plätze: kleinste Summe aus Energie-Abstand, Übergangs- und Flow-Kosten."""
    by_id = {c.id: c for c in pool}
    available = sorted((c for c in pool if c.id not in request.excluded), key=lambda c: c.id)
    usable = {c.id for c in available} | {i for i in request.locked.values() if i in by_id}
    slots = min(max(request.slots, max(request.locked, default=-1) + 1), len(usable))
    if slots <= 0:
        return []
    targets = target_curve(request.curve, slots)
    locked_ids = set(request.locked.values())
    noise = variety_noise(available, request.seed)

    beams: list[tuple[float, tuple[Candidate, ...]]] = [(0.0, ())]
    for position, target in enumerate(targets):
        previous_target = targets[position - 1] if position else None
        expanded = []
        for cost, chosen in beams:
            used = {c.id for c in chosen}

            def cost_of(c: Candidate) -> float:
                return step_cost(chosen, c, target, previous_target, noise.get(c.id, 0.0))

            if position in request.locked and request.locked[position] in by_id:
                options = [by_id[request.locked[position]]]
            else:
                options = [c for c in available if c.id not in used and c.id not in locked_ids]
                options = sorted(options, key=lambda c: (cost_of(c), c.id))[:CANDIDATES_PER_STEP]
            expanded += [(cost + cost_of(c), chosen + (c,)) for c in options]
        if not expanded:
            break
        beams = sorted(expanded, key=lambda b: (b[0], [c.id for c in b[1]]))[:BEAM_WIDTH]

    best = beams[0][1]
    return [PlannedSlot(i, targets[i], song, _alternatives(best, i, targets, available, request))
            for i, song in enumerate(best)]


def _alternatives(plan: tuple[Candidate, ...], index: int, targets: list[float], available: list[Candidate],
                  request: PlanRequest) -> tuple[Candidate, ...]:
    """Ersatz-Songs für einen Platz, die zum Song dort passen: ähnliche Energie, gleiches Genre bevorzugt,
    und harmonisch zu Vorgänger und Nachfolger. Nie ein Song aus dem Set."""
    song = plan[index]
    used = {c.id for c in plan} | set(request.locked.values())
    history = plan[:index]
    following = plan[index + 1] if index + 1 < len(plan) else None
    previous_target = targets[index - 1] if index else None

    def cost(c: Candidate) -> tuple[float, str]:
        after = transition_cost(c, following) if following else 0.0
        genre = ALTERNATIVE_GENRE_COST if song.genre and c.genre != song.genre else 0.0
        return step_cost(history, c, song.energy, previous_target) + after + genre, c.id

    return tuple(sorted((c for c in available if c.id not in used), key=cost)[:ALTERNATIVE_RESERVE])


# ==========================================
# REKORDBOX / AUSGABE
# ==========================================
def load_hot_cues(db: MasterDatabase) -> dict[str, list[tuple[str, int]]]:
    """{Song-ID: [(Name, Position in ms)]} aller Hot Cues – eine Abfrage statt einer pro Song."""
    cues: dict[str, list[tuple[str, int]]] = {}
    query = db.query(models.DjmdCue).filter(models.DjmdCue.Kind.in_(HOT_CUE_SLOTS),
                                             models.DjmdCue.rb_local_deleted == 0)
    for cue in query:
        if cue.InMsec is not None:
            cues.setdefault(str(cue.ContentID), []).append(((cue.Comment or "").strip(), int(cue.InMsec)))
    return cues


def read_beat_grid(db: MasterDatabase, content) -> BeatGrid | None:
    """Taktanfänge und mittleres Tempo aus der Rekordbox-Analyse (DAT), sonst None."""
    try:
        dat = db.read_anlz_file(content, "DAT")
        if dat is None or "PQTZ" not in [tag.type for tag in dat.tags]:
            return None
        beats, bpms, times = dat.get("beat_grid")
    except Exception as error:  # kaputte Analysedatei: Song wird nur nicht aufs Raster gelegt
        print(f"[i] Beatgrid von Song {content.ID} nicht lesbar: {error}", file=sys.stderr)
        return None
    downbeats = tuple(round(float(time) * 1000) for time, beat in zip(times, beats) if int(beat) == 1)
    if not downbeats:
        return None
    return BeatGrid(downbeats, float(sum(bpms) / len(bpms)) if len(bpms) else 0.0)


def with_beat_grids(db: MasterDatabase, plan: list[PlannedSlot]) -> list[PlannedSlot]:
    """Legt die Songs des Vorschlags (inkl. Alternativen) aufs Beatgrid – nur diese, damit es schnell bleibt."""
    grids: dict[str, BeatGrid | None] = {}

    def aligned(song: Candidate) -> Candidate:
        if song.id not in grids:
            content = db.get_content(ID=song.id)
            grids[song.id] = read_beat_grid(db, content) if content is not None else None
        return on_beat_grid(song, grids[song.id])

    return [replace(slot, song=aligned(slot.song), alternatives=tuple(aligned(a) for a in slot.alternatives))
            for slot in plan]


def load_pool(db: MasterDatabase, rules: Rules, locked_ids: set[str]) -> tuple[list[Candidate], dict[str, Candidate]]:
    """(passende Songs, gesperrte Songs außerhalb des Filters) – beide mit derselben relativen Energie."""
    songs = load_songs(db, find_folder(db, FOLDER_NAME), PLAYLIST_NAME)
    energies = load_energies(db, songs)
    hot_cues = load_hot_cues(db)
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
        length = int(content.Length or 0)
        cues = hot_cues.get(song_id, [])
        points = preview_points(cues, length)
        drop_ms, last_drop_ms = drop_points(cues)
        return Candidate(id=song_id, energy=energy, bpm=facts.bpm, key=facts.key,
                         title=content.Title or content.FileNameL or "",
                         artist=content.Artist.Name if content.Artist else "",
                         length=length, absolute_energy=value.energy,
                         energy_source=value.source,
                         path=content.FolderPath if is_local_file(content) else "",
                         preview_ms=points.preview_ms, mix_in_ms=points.mix_in_ms, mix_out_ms=points.mix_out_ms,
                         bpm_exact=round((content.BPM or 0) / 100, 2), drop_ms=drop_ms, last_drop_ms=last_drop_ms,
                         break_ms=break_point(cues), genre=facts.main_genre,
                         is_edit=is_edit(content.Artist.Name if content.Artist else "", content.Title or "",
                                         content.Label.Name if content.Label else ""))

    return [candidate(i, relative[i]) for i in matching], [candidate(i, relative[i]) for i in extra_ids]


def song_json(c: Candidate) -> dict:
    return {"id": c.id, "title": c.title, "artist": c.artist, "bpm": c.bpm, "key": c.key, "length": c.length,
            "energy": c.energy, "absolute_energy": c.absolute_energy, "energy_source": c.energy_source,
            "path": c.path, "preview_ms": c.preview_ms, "mix_in_ms": c.mix_in_ms, "mix_out_ms": c.mix_out_ms,
            "bpm_exact": c.bpm_exact, "drop_ms": c.drop_ms, "last_drop_ms": c.last_drop_ms,
            "break_ms": c.break_ms, "on_grid": c.on_grid, "genre": c.genre, "is_edit": c.is_edit}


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
        known = {c.id for c in pool + extra}
        locked = {pos: song_id for pos, song_id in requested_locks.items() if song_id in known}
        slots = int(data.get("slots") or slot_count(int(data.get("minutes", 60)),
                                                    float(data.get("minutes_per_track", 5)), len(pool)))
        # Ohne Seed aus der App: trotzdem jedes Mal ein neuer Vorschlag
        seed = data.get("seed")
        request = PlanRequest(curve=curve, slots=min(slots, MAX_SLOTS), locked=locked,
                              excluded=frozenset(str(i) for i in data.get("excluded") or []),
                              seed=int(seed) if seed is not None else random.SystemRandom().randrange(2**32))
        plan = with_beat_grids(db, plan_set(pool + extra, request))
    finally:
        db.close()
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
